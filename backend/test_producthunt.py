"""Test script to debug Product Hunt scraping with JavaScript execution."""
import asyncio
import json
from playwright.async_api import async_playwright

async def test_product_hunt():
    """Test fetching Product Hunt search by executing JavaScript in the page."""
    print("Starting Product Hunt test with JavaScript execution...")
    print("NOTE: A Chrome window will open. Please don't close it.")
    print()

    async with async_playwright() as p:
        print("Launching browser...")
        browser = await p.chromium.launch(
            headless=False,
            args=['--disable-blink-features=AutomationControlled', '--disable-dev-shm-usage', '--no-sandbox']
        )

        context = await browser.new_context(
            user_agent='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            viewport={'width': 1920, 'height': 1080},
            locale='en-US',
            timezone_id='America/New_York'
        )
        page = await context.new_page()

        try:
            print("Navigating to Product Hunt search...")
            await page.goto("https://www.producthunt.com/search?q=productivity", wait_until="domcontentloaded", timeout=120000)

            print("Waiting for page load...")
            await page.wait_for_timeout(20000)

            title = await page.title()
            print(f"Page title: {title}")

            # Try to extract data using JavaScript
            print("\nAttempting to extract posts via JavaScript...")

            # First check if __NEXT_DATA__ exists
            next_data = await page.evaluate("() => typeof window.__NEXT_DATA__")
            print(f"__NEXT_DATA__ type: {next_data}")

            # Try to get all links
            links = await page.evaluate("""
                () => {
                    const links = Array.from(document.querySelectorAll('a[href^="/posts/"]'));
                    return links.map(a => ({
                        href: a.getAttribute('href'),
                        text: a.textContent?.trim()
                    })).slice(0, 10);
                }
            """)
            print(f"\nFound {len(links)} /posts/ links:")
            for i, link in enumerate(links[:5]):
                print(f"  {i+1}. {link.get('href')} - {link.get('text', '')[:50]}")

            # Try to find product data in window object
            print("\nSearching for product data in window object...")
            window_keys = await page.evaluate("""
                () => {
                    const keys = [];
                    for (let key in window) {
                        if (key.includes('product') || key.includes('post') || key.includes('data') || key === '__NEXT_DATA__') {
                            keys.push(key);
                        }
                    }
                    return keys;
                }
            """)
            print(f"Relevant window keys: {window_keys}")

            # Try to get __NEXT_DATA__ content
            if '__NEXT_DATA__' in window_keys:
                next_data_content = await page.evaluate("""
                    () => {
                        const data = window.__NEXT_DATA__;
                        return {
                            hasProps: !!data.props,
                            hasPageProps: !!data.props?.pageProps,
                            pagePropsKeys: data.props?.pageProps ? Object.keys(data.props.pageProps) : []
                        };
                    }
                """)
                print(f"__NEXT_DATA__ structure: {json.dumps(next_data_content, indent=2)}")

            print("\nKeeping browser open for 5 seconds...")
            await page.wait_for_timeout(5000)

        finally:
            print("Closing browser...")
            await context.close()
            await browser.close()

def enumerate(iterable, start=0):
    """Simple enumerate function."""
    n = start
    for item in iterable:
        yield n, item
        n += 1

if __name__ == "__main__":
    asyncio.run(test_product_hunt())
