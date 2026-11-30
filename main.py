import requests
import threading
import queue
import concurrent.futures
import time
import os
import uuid

try:
    import yaml
except ImportError:
    print("PyYAML is required. Install it with: pip install pyyaml")
    exit(1)

from src.ui import *
from src.utils import *


# =============================================================================
# Config & File Loading
# =============================================================================

def load_config():
    """Load configuration from config.yml"""
    if not os.path.exists("config.yml"):
        Logger.Log("CONFIG", "config.yml not found, using defaults", Colors.yellow)
        return {
            "settings": {
                "max_threads": 5,
                "proxyless": False,
                "codes_per_session": 5,
                "max_retries": 3,
                "retry_delay": 2
            },
            "proxies": []
        }

    with open("config.yml", "r") as f:
        config = yaml.safe_load(f)

    if config is None:
        Logger.Log("CONFIG", "config.yml is empty, using defaults", Colors.yellow)
        return {
            "settings": {
                "max_threads": 5,
                "proxyless": False,
                "codes_per_session": 5,
                "max_retries": 3,
                "retry_delay": 2
            },
            "proxies": []
        }

    Logger.Log("CONFIG", "Configuration loaded successfully", Colors.blue)
    return config


def load_codes():
    """Load codes from input/codes.txt"""
    if not os.path.exists("input/codes.txt"):
        Logger.Log("INPUT", "input/codes.txt not found!", Colors.red)
        return []

    codes = []
    with open("input/codes.txt", "r") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                codes.append(line)

    Logger.Log("INPUT", f"Loaded {len(codes)} codes from input/codes.txt", Colors.blue)
    return codes


def load_accounts():
    """Load accounts from input/accounts.txt"""
    if not os.path.exists("input/accounts.txt"):
        Logger.Log("INPUT", "input/accounts.txt not found!", Colors.red)
        return []

    accounts = []
    with open("input/accounts.txt", "r") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                if ":" in line:
                    email, password = line.split(":", 1)
                    accounts.append({"email": email, "password": password})

    Logger.Log("INPUT", f"Loaded {len(accounts)} accounts from input/accounts.txt", Colors.blue)
    return accounts


# =============================================================================
# Proxy Manager (thread-safe rotation)
# =============================================================================

class ProxyManager:
    def __init__(self, config):
        self.proxies = config.get("proxies", [])
        self.proxyless = config.get("settings", {}).get("proxyless", False)
        self.lock = threading.Lock()
        self.index = 0

    def get_proxy(self):
        """Get next proxy in rotation. Returns None if proxyless or no proxies."""
        if self.proxyless or not self.proxies:
            return None

        with self.lock:
            proxy = self.proxies[self.index % len(self.proxies)]
            self.index += 1
            return proxy


# =============================================================================
# Thread-Safe Code Queue
# =============================================================================

class CodeQueue:
    def __init__(self, codes):
        self.queue = queue.Queue()
        for code in codes:
            self.queue.put(code)
        self.total = len(codes)

    def get_batch(self, batch_size):
        """Get a batch of codes. Returns list (possibly empty)."""
        codes = []
        for _ in range(batch_size):
            try:
                codes.append(self.queue.get_nowait())
            except queue.Empty:
                break
        return codes

    def return_batch(self, codes):
        """Return unused codes back to the queue."""
        for code in codes:
            self.queue.put(code)

    def is_empty(self):
        return self.queue.empty()

    def remaining(self):
        return self.queue.qsize()


# =============================================================================
# Account Worker
# =============================================================================

class AccountWorker:
    def __init__(self, account, code_queue, proxy_manager, config):
        self.email = account["email"]
        self.password = account["password"]
        self.code_queue = code_queue
        self.proxy_manager = proxy_manager
        self.config = config

        self.session = requests.Session()
        self.api_session = requests.Session()

        settings = config.get("settings", {})
        self.codes_per_session = settings.get("codes_per_session", 5)
        self.max_retries = settings.get("max_retries", 3)
        self.retry_delay = settings.get("retry_delay", 2)

        # Setup proxy for this worker
        proxy = proxy_manager.get_proxy()
        if proxy:
            formatted = get_formatted_proxy(proxy)
            if formatted:
                self.proxies = formatted
                self.session.proxies.update(self.proxies)
                self.api_session.proxies.update(self.proxies)
            else:
                self.proxies = None
        else:
            self.proxies = None

    # ------------------------------------------------------------------
    # Login -> get office token
    # ------------------------------------------------------------------

    def login(self):
        """Login to get office token. Returns office_token or None on failure."""
        url = "http://37.114.37.107:8426/login"

        payload = {
            "email": self.email,
            "password": self.password,
            "get_xbl_token": False,
            "get_app_token": False,
            "get_outlook_token": False,
            "get_office_token": True
        }

        if self.proxies:
            payload["proxy"] = self.proxies["http"]

        for attempt in range(self.max_retries):
            try:
                res = self.api_session.post(url, json=payload, timeout=30)

                if res.status_code == 200:
                    Logger.Log("API", "Successfully logged in", Colors.blue, acc=self.email)
                    office_token = res.json().get("office_token", {}).get("access_token")
                    if office_token:
                        return office_token
                    else:
                        Logger.Log("API", "No office_token in response", Colors.red, acc=self.email)
                        return None

                elif res.status_code == 400:
                    Logger.Log("API", "Missing fields in request", Colors.red, acc=self.email)
                    return None
                elif res.status_code == 401:
                    Logger.Log("API", "Invalid credentials or proxy blocked", Colors.red, acc=self.email)
                    return None
                elif res.status_code == 403:
                    Logger.Log("API", "IP flagged by Microsoft", Colors.red, acc=self.email)
                    return None
                elif res.status_code == 500:
                    Logger.Log("API", f"Internal server error (attempt {attempt+1}/{self.max_retries})",
                               Colors.red, acc=self.email)
                    if attempt < self.max_retries - 1:
                        time.sleep(self.retry_delay)
                    continue
                else:
                    Logger.Log("API", f"Unexpected status: {res.status_code}",
                               Colors.red, acc=self.email)
                    return None

            except requests.exceptions.Timeout:
                Logger.Log("API", f"Timeout (attempt {attempt+1}/{self.max_retries})",
                           Colors.red, acc=self.email)
                if attempt < self.max_retries - 1:
                    time.sleep(self.retry_delay)
                continue
            except requests.exceptions.RequestException as e:
                Logger.Log("API", f"Request failed: {e}", Colors.red, acc=self.email)
                return None

        return None

    # ------------------------------------------------------------------
    # Validate a single code
    # ------------------------------------------------------------------

    def validate_code(self, office_token, code):

        url = "https://setup.office.com/api/v2.0/token/validate"
        headers = {
            "sec-ch-ua-platform": "\"Windows\"",
            "authorization": f"Bearer {office_token}",
            "x-redemptionchannel": "Direct",
            "x-msctid": uuid.uuid4().hex,
            "sec-ch-ua": "\"Not;A=Brand\";v=\"8\", \"Chromium\";v=\"150\", \"Google Chrome\";v=\"150\"",
            "sec-ch-ua-mobile": "?0",
            "x-officeculture": "en-US",
            "accept": "application/json",
            "content-type": "application/json",
            "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36",
            "origin": "https://setup.office.com",
            "sec-fetch-site": "same-origin",
            "sec-fetch-mode": "cors",
            "sec-fetch-dest": "empty",
            "referer": "https://setup.office.com/",
            "accept-language": "en-US,en;q=0.9",
            "priority": "u=1, i",
        }

        body = {
            "retryWithDifferentMarket": False,
            "shouldCheckAsProductKey": True,
            "value": code
        }

        for attempt in range(self.max_retries):
            try:
                response = self.session.post(url=url, headers=headers, json=body, timeout=30)

                # --- 200: Valid code ---
                if response.status_code == 200:
                    data = response.json()
                    display_title = data.get("product", {}).get("displayTitle", "Unknown")
                    sku_big_id = data.get("product", {}).get("skuBigId", "Unknown")
                    Logger.Log("MSFT", f"✓ Valid code!", Colors.green, acc=self.email,
                               code=code, extra=f"{display_title} | {sku_big_id}")
                    with open("output/valid_codes.txt", "a") as f:
                        f.write(f"{self.email}:{self.password}:{code}:{display_title}:{sku_big_id}\n")
                    return True

                # --- 401: Token expired ---
                elif response.status_code == 401:
                    Logger.Log("MSFT", "Token expired, need re-login", Colors.yellow, acc=self.email)
                    return None

                # --- 400: Invalid code ---
                elif response.status_code == 400:
                    try:
                        err_data = response.json()
                        err_msg = str(err_data).lower()
                        if "token" in err_msg or "unauthorized" in err_msg:
                            Logger.Log("MSFT", "Token issue, need re-login", Colors.yellow, acc=self.email)
                            return None
                    except:
                        pass

                    Logger.Log("MSFT", f"✗ Invalid code", Colors.red, acc=self.email, code=code)
                    with open("output/invalid_codes.txt", "a") as f:
                        f.write(f"{self.email}:{self.password}:{code}\n")
                    return False

                # --- Other: Check for "already redeemed" ---
                else:
                    try:
                        err_data = response.json()
                        code_val = err_data.get("code")
                        inner_err = err_data.get("innerError", {})
                        redacted_email = inner_err.get("redactedEmailAddress")
                        redeemed_date = inner_err.get("redeemedDate")

                        if code_val or redacted_email:
                            Logger.Log("MSFT", "Code already redeemed", Colors.red, acc=self.email,
                                       code=code, error_code=code_val,
                                       extra=f"By: {redacted_email}, On: {redeemed_date}")
                            with open("output/claimed.txt", "a") as f:
                                f.write(f"{self.email}:{self.password}:{code}\n")
                            return False
                    except:
                        pass

                    Logger.Log("MSFT", f"Unexpected response {response.status_code} (attempt {attempt+1})",
                               Colors.yellow, acc=self.email, code=code)
                    if attempt < self.max_retries - 1:
                        time.sleep(self.retry_delay)
                        continue
                    return False

            except requests.exceptions.Timeout:
                Logger.Log("MSFT", f"Timeout on code (attempt {attempt+1})",
                           Colors.yellow, acc=self.email, code=code)
                if attempt < self.max_retries - 1:
                    time.sleep(self.retry_delay)
                    continue
                return False
            except requests.exceptions.RequestException as e:
                Logger.Log("MSFT", f"Request failed: {e}", Colors.red, acc=self.email, code=code)
                return False

        return False


    def run(self):
        """
        Main loop for one account:
          1. Check if codes remain → if not, exit
          2. Login → get office token
          3. If login fails → account dead, exit
          4. Grab a batch of codes (up to codes_per_session)
          5. Validate each code in batch
          6. After batch, loop back to step 1
          7. If token expires mid-batch → re-login & retry
        """
        Logger.Log("WORKER", "Started processing account", Colors.cyan, acc=self.email)

        while not self.code_queue.is_empty():
            # Step 1: Login FIRST (before grabbing codes)
            # This naturally prevents the race condition where all workers
            # grab codes simultaneously at startup.
            Logger.Log("WORKER", "Logging in to get office token...", Colors.cyan, acc=self.email)
            office_token = self.login()

            if not office_token:
                # Login failed → account is dead
                Logger.Log("WORKER", "Account is invalid, moving to next", Colors.red, acc=self.email)
                with open("output/invalid_accounts.txt", "a") as f:
                    f.write(f"{self.email}:{self.password}\n")
                return  # Exit this worker

            # Step 2: Now grab codes (other workers are still logging in)
            codes = self.code_queue.get_batch(self.codes_per_session)
            if not codes:
                # Queue got emptied by another worker while we were logging in
                Logger.Log("WORKER", "No more codes available", Colors.cyan, acc=self.email)
                break

            Logger.Log("WORKER", f"Got {len(codes)} code(s), validating...", Colors.cyan,
                       acc=self.email, extra=f"batch of {len(codes)}")

            # Step 3: Try each code in the batch
            consecutive_token_failures = 0
            max_token_failures = 3

            for i, code in enumerate(codes):
                result = self.validate_code(office_token, code)

                if result is None:
                    # Token expired mid-session → re-login and retry
                    remaining = codes[i:]  # codes[i] onwards (including current)
                    consecutive_token_failures += 1

                    # If too many consecutive token failures, account is rate-limited
                    if consecutive_token_failures >= max_token_failures:
                        Logger.Log("WORKER", f"Account keeps failing after {max_token_failures} re-logins — rate limited",
                                   Colors.yellow, acc=self.email, extra=f"returning {len(remaining)} code(s)")
                        self.code_queue.return_batch(remaining)
                        return

                    Logger.Log("WORKER", "Token expired, re-logging for fresh token...",
                               Colors.yellow, acc=self.email)

                    office_token = self.login()

                    if not office_token:
                        # Re-login failed → account dead, return remaining
                        Logger.Log("WORKER", f"Re-login failed, returning {len(remaining)} code(s) to queue",
                                   Colors.yellow, acc=self.email)
                        self.code_queue.return_batch(remaining)

                        with open("output/invalid_accounts.txt", "a") as f:
                            f.write(f"{self.email}:{self.password}\n")

                        Logger.Log("WORKER", "Account is invalid, moving to next",
                                   Colors.red, acc=self.email)
                        return

                    # Retry this code with fresh token
                    result = self.validate_code(office_token, code)

                    # If fresh token ALSO fails validation, account is rate-limited
                    if result is None:
                        consecutive_token_failures += 1
                        Logger.Log("WORKER", f"Fresh token also fails — account is blocked/rate-limited",
                                   Colors.yellow, acc=self.email, extra=f"returning {len(remaining)} code(s)")
                        self.code_queue.return_batch(remaining)
                        with open("output/invalid_accounts.txt", "a") as f:
                            f.write(f"{self.email}:{self.password}\n")
                        Logger.Log("WORKER", "Account is blocked, moving to next",
                                   Colors.red, acc=self.email)
                        return
                    else:
                        # Fresh token worked, reset failure counter
                        consecutive_token_failures = 0

            Logger.Log("WORKER", f"Completed batch of {len(codes)} code(s)", Colors.cyan, acc=self.email)

        Logger.Log("WORKER", "No more codes, worker finished", Colors.cyan, acc=self.email)


def main():

    try:
        config = load_config()
    except Exception as e:
        Logger.Log("CONFIG", f"Failed to load config.yml: {e}", Colors.red)
        return

    codes = load_codes()
    if not codes:
        Logger.Log("MAIN", "No codes loaded -> exiting", Colors.red)
        return

    accounts = load_accounts()
    if not accounts:
        Logger.Log("MAIN", "No accounts loaded -> exiting", Colors.red)
        return

    os.makedirs("output", exist_ok=True)

    code_queue = CodeQueue(codes)

    proxy_manager = ProxyManager(config)

    settings = config.get("settings", {})
    max_threads = settings.get("max_threads", 5)

    Logger.Log("MAIN", f"Starting: {len(accounts)} accounts, {len(codes)} codes, {max_threads} threads",
               Colors.cyan)


    with concurrent.futures.ThreadPoolExecutor(max_workers=max_threads) as executor:
        initial_count = min(max_threads, len(accounts))
        futures = set()
        for i in range(initial_count):
            worker = AccountWorker(accounts[i], code_queue, proxy_manager, config)
            futures.add(executor.submit(worker.run))

        next_account_idx = initial_count

        while futures:
            done, futures = concurrent.futures.wait(
                futures, return_when=concurrent.futures.FIRST_COMPLETED
            )

            for completed_future in done:
                try:
                    completed_future.result()
                except Exception as e:
                    Logger.Log("MAIN", f"Worker thread exception: {e}", Colors.red)

            while len(futures) < max_threads and next_account_idx < len(accounts):
                if code_queue.is_empty():
                    break
                worker = AccountWorker(accounts[next_account_idx], code_queue, proxy_manager, config)
                next_account_idx += 1
                futures.add(executor.submit(worker.run))

    remaining = code_queue.remaining()
    if remaining > 0:
        Logger.Log("MAIN", f"Stopped - no more accounts available. {remaining} codes remaining.",
                   Colors.yellow)
    else:
        Logger.Log("MAIN", "All codes processed successfully!", Colors.green)

    Logger.Log("MAIN", "Done.", Colors.green)


if __name__ == "__main__":
    main()
