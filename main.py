import json
import logging
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

MEROSHARE_URL = "https://meroshare.cdsc.com.np/#/login"
ELIGIBLE_TYPES = {"IPO", "FPO", "RESERVED"}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler(f"meroshare_{__import__('datetime').datetime.now():%Y-%m-%d}.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)

def login(page, user):
    logging.info("%s: Opening MeroShare login", user["name"])

    page.goto(MEROSHARE_URL, wait_until="domcontentloaded")
    page.locator(".select2-selection").first.click()

    search = page.locator(".select2-search__field")
    search.fill(user["dp"])

    page.locator(".select2-results__option").filter(
        has_text=user["dp"]
    ).first.click()

    page.locator("#username").fill(str(user["username"]))
    page.locator("#password").fill(user["password"])
    page.locator("button.sign-in").click()

    try:
        page.wait_for_url(
            lambda url: (
                "#/loginPasswordChange" in str(url)
                or "#/accountExpire/Demat" in str(url)
                or "#/dashboard" in str(url)
            ),
            timeout=5000
        )

    except PlaywrightTimeoutError:
        logging.error(
            "%s: Login timed out or redirected to an unexpected page. URL: %s",
            user["name"],
            page.url
        )
        raise Exception("Login failed or unexpected redirect")

    current_url = page.url

    if "#/loginPasswordChange" in current_url:
        logging.warning(
            "%s: Password expired. Skipping account.",
            user["name"]
        )
        raise Exception("PASSWORD_EXPIRED")

    if "#/accountExpire/Demat" in current_url:
        logging.warning(
            "%s: Demat account expired: Renewal required. Skipping account.",
            user["name"]
        )
        raise Exception("ACCOUNT_EXPIRED")

    page.locator("a[href='#/asba']").wait_for(
        state="visible",
        timeout=5000
    )

    logging.info("%s: Login successful", user["name"])

def go_to_asba(page):
    try:
        page.locator("a[href='#/asba']").click()
        page.locator(".company-list").first.wait_for(
            state="visible",
            timeout=5000
        )
        return True

    except PlaywrightTimeoutError:
        logging.error("Could not open the ASBA company list")
        return False

def get_companies(page):
    return page.locator(".company-list")

def get_eligible_companies(page):
    eligible = []
    companies = get_companies(page)

    for index in range(companies.count()):
        company = companies.nth(index)

        try:
            share_type = company.locator(".share-of-type").inner_text().strip().upper()

            if share_type not in ELIGIBLE_TYPES:
                continue

            name = company.locator(".company-name").inner_text().strip()
            edit_button = company.locator("button.btn-issue").filter(has_text="Edit")

            if edit_button.count() > 0:
                logging.info("Already applied: %s. Skipping.", name)
                continue

            eligible.append({
                "index": index,
                "name": name,
                "share_type": share_type
            })

        except Exception as error:
            logging.warning(
                "Could not read listing at index %s: %s",
                index,
                error
            )

    return eligible

def open_company_application(page, listing):
    companies = get_companies(page)

    if listing["index"] >= companies.count():
        raise Exception("Listing index is no longer available")

    company = companies.nth(listing["index"])

    current_name = company.locator(".company-name").inner_text().strip()
    current_type = company.locator(".share-of-type").inner_text().strip().upper()

    if current_name != listing["name"]:
        raise Exception("Company name changed; refusing to continue")

    if current_type != listing["share_type"]:
        raise Exception("Share type changed; refusing to continue")

    edit_button = company.locator("button.btn-issue").filter(has_text="Edit")

    if edit_button.count() > 0:
        logging.info(
            "%s: Already applied. Skipping.",
            listing["name"]
        )
        return False

    apply_button = company.locator("button.btn-issue").filter(has_text="Apply")
    if apply_button.count() == 0:
        logging.info(
            "%s: Apply button unavailable. Skipping.",
            listing["name"]
        )
        return False

    apply_button.click()

    page.locator("#selectBank").wait_for(
        state="visible",
        timeout=5000
    )

    return True

def select_bank_and_account(page, user):
    bank = page.locator("#selectBank")
    bank.wait_for(state="visible")
    bank.select_option(index=1)

    account = page.locator("#accountNumber")
    account.wait_for(state="visible", timeout=5000)
    account.select_option(index=1)

def get_minimum_quantity(page):
    groups = page.locator(".form-group")

    for index in range(groups.count()):
        group = groups.nth(index)
        text = group.inner_text()

        if "Minimum Quantity" in text:
            value = group.locator(".form-value span").inner_text().strip()

            if value.isdigit():
                return value

    raise Exception("Could not determine minimum quantity")

def fill_application_form(page, user, listing):
    logging.info(
        "%s: Preparing application for %s",
        user["name"],
        listing["name"]
    )

    select_bank_and_account(page, user)

    minimum_quantity = get_minimum_quantity(page)

    quantity_field = page.locator("#appliedKitta")
    quantity_field.fill(minimum_quantity)
    quantity_field.press("ArrowLeft")
    quantity_field.press("ArrowRight")
    page.locator("#crnNumber").fill(str(user["crn"]))
    page.locator("#disclaimer").check()

    branch = page.locator("#selectBranch").input_value()

    print("\n----------------------------------------")
    print("APPLICATION REVIEW")
    print("----------------------------------------")
    print("User:", user["name"])
    print("Company:", listing["name"])
    print("Share type:", listing["share_type"])
    print("Quantity:", minimum_quantity)
    print("Bank branch:", branch)
    print("----------------------------------------")

    input(
        "Review the application form in the browser. "
        "Press Enter to proceed to the confirmation page..."
    )

    page.get_by_role("button", name="Proceed").click()

    page.locator("#transactionPIN").wait_for(
        state="visible",
        timeout=5000
    )

def submit_application(page, user, listing):
    print("\nFINAL APPLICATION SUBMISSION")
    print("User:", user["name"])
    print("Company:", listing["name"])
    print("Share type:", listing["share_type"])

    page.locator("#transactionPIN").fill(str(user["pin"]))

    apply_button = page.locator(
        ".confirm-page-btn button[type='submit']"
    )

    page.wait_for_function(
        """() => {
            const button = document.querySelector(
                '.confirm-page-btn button[type="submit"]'
            );
            return button && !button.disabled;
        }"""
    )
    apply_button.click()

    logging.info(
        "%s: Submission button clicked for %s",
        user["name"],
        listing["name"]
    )

    return True

def wait_for_company_list(page):
    page.locator(".company-list").first.wait_for(
        state="visible",
        timeout=5000
    )

def process_user(playwright, user):
    logging.info("Starting account: %s", user["name"])

    browser = None
    context = None

    try:
        browser = playwright.chromium.launch(
            headless=False,
            slow_mo=100
        )

        context = browser.new_context()
        page = context.new_page()

        login(page, user)

        if not go_to_asba(page):
            raise Exception("Could not access ASBA")

        eligible = get_eligible_companies(page)

        logging.info(
            "%s: Found %s eligible listings",
            user["name"],
            len(eligible)
        )

        for listing in eligible:
            logging.info(
                "%s: Processing %s (%s)",
                user["name"],
                listing["name"],
                listing["share_type"]
            )

            try:
                open_company_application(page, listing)

                if not opened:
                    continue

                fill_application_form(
                    page,
                    user,
                    listing
                )

                submitted = submit_application(
                    page,
                    user,
                    listing
                )

                if not submitted:
                    page.locator("button[previousstep]").click()

                    wait_for_company_list(page)
                    continue

                wait_for_company_list(page)

            except Exception:
                logging.exception(
                    "%s: Error processing listing for %s. "
                    "Stopping this account and moving to the next user.",
                    user["name"],
                    listing["name"]
                )
                return

    except Exception:
        logging.exception(
            "%s: Account processing failed. "
            "Moving to the next user.",
            user["name"]
        )

    finally:
        if context:
            try:
                context.close()
            except Exception:
                logging.exception(
                    "%s: Error closing browser context",
                    user["name"]
                )

        if browser:
            try:
                browser.close()
            except Exception:
                logging.exception(
                    "%s: Error closing browser",
                    user["name"]
                )

        logging.info(
            "Finished account: %s",
            user["name"]
        )

def main():
    credentials = Path(__file__).parent / "credentials.json"

    with credentials.open("r", encoding="utf-8") as file:
        data = json.load(file)

    users = data.get("users", [])

    if not users:
        logging.error("No users found in the json file")
        return

    with sync_playwright() as playwright:
        for user in users:
            process_user(playwright, user)

if __name__ == "__main__":
    main()