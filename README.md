# Microsoft Code Validation Tool

A multithreaded utility for validating Microsoft redeem codes and checking whether they are valid for Minecraft Capes. The tool manages account workers, proxy rotation, request retries, office-token sessions, and writes results to categorized text files.

## Features

- Concurrent account processing with a configurable thread limit
- Proxy support with automatic round-robin proxy assignment
- Optional proxyless mode
- Configurable codes per office-token session
- Automatic retries for timeouts and server errors
- Automatic token re-login when validation responses indicate an expired token
- Separate output files for valid, invalid, claimed, and account results

## Requirements

- Windows
- Python 3.10 or newer
- Internet access
- Microsoft accounts and setup codes that you are authorized to use

## Installation

Clone or download the project, open a terminal in the project directory, and run:

```bat
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
```

Alternatively, use the included launcher, which creates the virtual environment and installs dependencies automatically:

```bat
start.bat
```

## Configuration

Edit `config.yml` before running the tool.

```yaml
settings:
  max_threads: 5
  proxyless: false
  codes_per_session: 10
  max_retries: 3
  retry_delay: 2

proxies:
  # - "user:pass@ip:port"
  # - "ip:port:user:pass"
```

| Setting | Description |
| --- | --- |
| `max_threads` | Maximum number of account workers running concurrently |
| `proxyless` | Set to `true` to connect directly instead of using proxies |
| `codes_per_session` | Number of codes validated before refreshing the office token |
| `max_retries` | Maximum attempts for each retriable request |
| `retry_delay` | Delay in seconds between retry attempts |

When `proxyless` is `false`, add proxies to the `proxies` list. Supported formats are:

- `user:pass@ip:port`
- `ip:port:user:pass`
- `ip:port` for proxyless environments

## Input Files

### Accounts

Place authorized account credentials in `input/accounts.txt`, one account per line:

```text
email@example.com:password
```

Lines beginning with `#` are ignored.

> [!WARNING]
> Keep this file private. Never commit account credentials or other secrets to source control. (Thanks claude claude for telling me that)

### Codes

Place setup codes in `input/codes.txt`, one code per line:

```text
XXXXX-XXXXX-XXXXX-XXXXX-XXXXX
```

Lines beginning with `#` are ignored.

## Usage

From the project directory, run:

```bat
python main.py
```

Or start it through the Windows batch launcher:

```bat
start.bat
```

The tool loads `config.yml`, `input/accounts.txt`, and `input/codes.txt`, then processes the code queue across the configured number of worker threads.

## Output Files

Results are stored in the `output/` directory:

| File | Contents |
| --- | --- |
| `valid_codes.txt` | Valid codes, account details, product title, and SKU |
| `invalid_codes.txt` | Codes rejected as invalid |
| `claimed.txt` | Codes already associated with another account |
| `invalid_accounts.txt` | Accounts that could not complete login or became unavailable |

The output directory is created automatically if it does not exist.

## Project Structure

```text
.
|-- config.yml
|-- main.py
|-- requirements.txt
|-- start.bat
|-- input/
|   |-- accounts.txt
|   `-- codes.txt
|-- output/
`-- src/
    |-- ui.py
    `-- utils.py
```

## Troubleshooting

### `config.yml not found`

The tool uses default settings when `config.yml` is missing. Create the file or restore it from this repository.

### No accounts or codes loaded

Confirm that `input/accounts.txt` and `input/codes.txt` exist and contain entries in the formats shown above.

### Requests fail or accounts are blocked

- Verify the account credentials and network connection
- Review proxy credentials and address formats
- Lower `max_threads`
- Increase `retry_delay`
- Enable `proxyless` only if direct connections are permitted

## Responsible Use

Use this tool only with accounts and codes you own or are explicitly authorized to process. Do not use stolen, leaked, shared, or unlawfully obtained credentials or codes. Respect Microsoft terms of service, applicable laws, and the access limits of any account or network you use.
