#!/usr/bin/env python3
"""
ChatGPT Scraper via ScrapingAnt API
Interacts with ChatGPT using browser rendering, enables web search,
submits a prompt, and extracts the response.
"""

import argparse
import base64
import sys
from urllib.parse import urlencode

import requests
from bs4 import BeautifulSoup

API_KEY = "<YOUR_SCRAPINGANT_API_KEY>"
BASE_URL = "https://api.scrapingant.com/v2/general"
CHATGPT_URL = "https://chatgpt.com"


def encode_js_snippet(js_code: str) -> str:
    """Encode JavaScript snippet for ScrapingAnt API (Base64 only, URL encoding handled by urlencode)."""
    js_b64 = base64.b64encode(js_code.encode()).decode()
    return js_b64


def build_interaction_js(prompt: str, enable_search: bool = True, wait_time: int = 35000) -> str:
    """
    Build JavaScript snippet to interact with ChatGPT.

    Steps:
    1. Wait for page to stabilize
    2. Click Search button to enable web search (if enabled)
    3. Input prompt text into ProseMirror editor using execCommand
    4. Submit by clicking the send button
    5. Wait for response to complete
    """
    # Escape prompt for JavaScript string
    escaped_prompt = prompt.replace('\\', '\\\\').replace("'", "\\'").replace('\n', '\\n').replace('\r', '\\r')

    # Build search click code (without function wrapper)
    search_js = """
// Click Search button to enable web search
const searchBtn = document.querySelector('[data-testid="composer-button-search"]');
if (searchBtn) {
  searchBtn.click();
  await new Promise(r => setTimeout(r, 1500));
}
""" if enable_search else ""

    js_code = f"""
// Wait for page to fully load
await new Promise(r => setTimeout(r, 4000));

{search_js}

const promptText = '{escaped_prompt}';

// Find the ProseMirror input
const proseMirror = document.querySelector('#prompt-textarea');
if (proseMirror) {{
  // Click and focus
  proseMirror.click();
  proseMirror.focus();
  await new Promise(r => setTimeout(r, 500));

  // Use execCommand to insert text (works with contenteditable)
  document.execCommand('selectAll', false, null);
  document.execCommand('insertText', false, promptText);
  await new Promise(r => setTimeout(r, 1000));

  // If execCommand didn't work, try innerHTML
  if (!proseMirror.innerText.trim() || proseMirror.innerText.includes('Ask anything')) {{
    proseMirror.innerHTML = '<p>' + promptText + '</p>';
    proseMirror.dispatchEvent(new Event('input', {{ bubbles: true }}));
    await new Promise(r => setTimeout(r, 1000));
  }}
}}

// Also try the hidden textarea
const textarea = document.querySelector('textarea[name="prompt-textarea"]');
if (textarea) {{
  textarea.value = promptText;
  textarea.dispatchEvent(new Event('input', {{ bubbles: true }}));
  await new Promise(r => setTimeout(r, 500));
}}

// Wait for send button to appear
await new Promise(r => setTimeout(r, 2000));

// Click send button
let sendBtn = document.querySelector('#composer-submit-button');
if (!sendBtn) sendBtn = document.querySelector('[data-testid="send-button"]');
if (!sendBtn) sendBtn = document.querySelector('button[aria-label*="Send"]');

if (sendBtn) {{
  sendBtn.click();
}}

// Wait for response
await new Promise(r => setTimeout(r, {wait_time}));
"""
    return js_code


def make_scrapingant_request(js_snippet: str, wait_selector: str = None) -> str:
    """Make request to ScrapingAnt API and return HTML response."""
    params = {
        "url": CHATGPT_URL,
        "browser": "true",
        "proxy_type": "datacenter",
        "proxy_country": "US",
        "js_snippet": js_snippet,
    }

    if wait_selector:
        params["wait_for_selector"] = wait_selector

    headers = {
        "x-api-key": API_KEY
    }

    url = f"{BASE_URL}?{urlencode(params, safe='')}"

    print("Making request to ScrapingAnt...")
    response = requests.get(url, headers=headers, timeout=120)

    if response.status_code == 200:
        return response.text
    else:
        raise Exception(f"API request failed: {response.status_code} - {response.text}")


def extract_response(html: str) -> str:
    """Extract ChatGPT response from HTML."""
    soup = BeautifulSoup(html, 'html.parser')

    # Primary method: Find assistant message by data attribute
    assistant_msgs = soup.find_all(attrs={'data-message-author-role': 'assistant'})
    if assistant_msgs:
        # Get the last (most recent) assistant response
        last_msg = assistant_msgs[-1]

        # Get full text content
        text = last_msg.get_text(separator=' ', strip=True)
        return text

    # Fallback: Look for article elements with ChatGPT response
    for article in soup.find_all('article'):
        text = article.get_text(separator=' ', strip=True)
        if 'ChatGPT said:' in text:
            parts = text.split('ChatGPT said:')
            if len(parts) > 1:
                return parts[1].strip()

    # Last resort
    main = soup.find('main') or soup.find('body')
    if main:
        for element in main.find_all(['script', 'style', 'nav', 'header', 'footer']):
            element.decompose()
        text = main.get_text(separator=' ', strip=True)
        if len(text) > 100:
            return text[:1000] + "..." if len(text) > 1000 else text

    return "Could not extract response from page"


def scrape_chatgpt(prompt: str, enable_search: bool = True, wait_time: int = 35000) -> str:
    """
    Main function to scrape ChatGPT with a prompt.

    Args:
        prompt: The prompt to send to ChatGPT
        enable_search: Whether to enable web search mode
        wait_time: Time to wait for response in milliseconds

    Returns:
        The full ChatGPT response text
    """
    print(f"Prompt: {prompt}")
    print(f"Web search: {'enabled' if enable_search else 'disabled'}")
    print(f"Wait time: {wait_time}ms")
    print("-" * 50)

    # Build and encode the JavaScript snippet
    js_code = build_interaction_js(prompt, enable_search, wait_time)
    js_encoded = encode_js_snippet(js_code)

    # Make the API request
    html = make_scrapingant_request(js_encoded)

    # Save HTML for debugging
    with open("chatgpt_response.html", "w", encoding="utf-8") as f:
        f.write(html)
    print(f"HTML saved to chatgpt_response.html ({len(html)} bytes)")

    # Extract the response
    response = extract_response(html)

    return response


def run_cli():
    parser = argparse.ArgumentParser(description="Scrape ChatGPT via ScrapingAnt API")
    parser.add_argument("prompt", help="The prompt to send to ChatGPT")
    parser.add_argument("--no-search", action="store_true", help="Disable web search mode")
    parser.add_argument("--wait", type=int, default=35000, help="Wait time for response in ms (default: 35000)")

    args = parser.parse_args()

    try:
        response = scrape_chatgpt(
            prompt=args.prompt,
            enable_search=not args.no_search,
            wait_time=args.wait
        )

        print("\n" + "=" * 50)
        print("CHATGPT RESPONSE:")
        print("=" * 50)
        print(response)

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    run_cli()
