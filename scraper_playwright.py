import asyncio
import time
import random
import os
import re
import json
import sys
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
from playwright.async_api import async_playwright
import requests

# Fix Windows console output encoding
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

class ContractorForemanPlaywrightScraper:
    def __init__(self, base_url="https://kb.contractorforeman.com/knowledge-base/"):
        self.base_url = base_url
        self.base_domain = "https://kb.contractorforeman.com"
        self.output_dir = "contractor_foreman_kb"
        self.scraped_urls = set()
        
        # Create a session for downloading images
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        })
        
    async def initialize(self):
        # Setup Playwright
        print("Setting up Playwright browser...")
        self.playwright = await async_playwright().start()
        
        # Use chromium for better compatibility with most sites
        self.browser = await self.playwright.chromium.launch(
            headless=True,  # True for headless mode, False to see the browser
        )
        
        # Create a context with specific options to avoid detection
        self.context = await self.browser.new_context(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            viewport={'width': 1920, 'height': 1080},
            accept_downloads=True,
            java_script_enabled=True,
            locale='en-US',
            timezone_id='Europe/London',
            # Additional options to bypass detection
            extra_http_headers={
                'Accept-Language': 'en-US,en;q=0.9',
                'Sec-Ch-Ua': '"Chromium";v="120", "Google Chrome";v="120"',
                'Sec-Ch-Ua-Mobile': '?0',
                'Sec-Ch-Ua-Platform': '"Windows"',
            }
        )
        
        # Create a new page
        self.page = await self.context.new_page()
        
        # Set a default timeout
        self.page.set_default_timeout(30000)
        
        # Enable JavaScript
        await self.page.evaluate("() => { Object.defineProperty(navigator, 'webdriver', { get: () => undefined }); }")
        
    async def cleanup(self):
        """Clean up resources"""
        if hasattr(self, 'browser'):
            await self.browser.close()
        if hasattr(self, 'playwright'):
            await self.playwright.stop()
        print("Browser closed.")
            
    def create_folder_structure(self):
        """Create base output directory"""
        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir)
    
    def sanitize_filename(self, name):
        """Convert title to safe filename"""
        name = re.sub(r'[<>:"/\\|?*]', '', name)
        name = name.strip().replace(' ', '_')
        return name[:100]  # Limit length
        
    async def download_image(self, img_url, article_folder):
        """Download an image to the article folder"""
        try:
            if not img_url.startswith('http'):
                img_url = urljoin(self.base_domain, img_url)
            
            # Skip certain images (logos, icons, etc)
            if any(skip in img_url.lower() for skip in ['logo', 'icon', 'avatar', 'btn']):
                return None
                
            # Get cookies from browser context and add to requests session
            cookies = await self.context.cookies()
            for cookie in cookies:
                self.session.cookies.set(cookie['name'], cookie['value'], domain=cookie['domain'])
                
            # Download the image
            response = self.session.get(img_url, timeout=30)
            response.raise_for_status()
            
            # Get filename from URL
            filename = os.path.basename(urlparse(img_url).path)
            if not filename or len(filename) < 3:
                filename = f"image_{hash(img_url)}.jpg"
            
            img_path = os.path.join(article_folder, filename)
            
            with open(img_path, 'wb') as f:
                f.write(response.content)
            
            print(f"    + Downloaded image: {filename}")
            return filename
                
        except Exception as e:
            print(f"    ! Failed to download image {img_url}: {e}")
            return None
            
    async def get_modules_and_articles(self):
        """Extract all modules and their articles from the sidebar"""
        print("Fetching modules and articles structure...")
        
        try:
            # Navigate to the knowledge base page
            print("Navigating to knowledge base...")
            try:
                # More robust navigation with multiple fallbacks
                response = await self.page.goto(self.base_url, wait_until='load', timeout=60000)
                
                # Wait for network to be idle and any potential redirects/scripts to complete
                print("Waiting for page to stabilize...")
                await self.page.wait_for_load_state('networkidle', timeout=60000)
                
                # Additional waiting to ensure page is fully loaded
                await asyncio.sleep(10)
                
                print(f"Navigation complete. Status: {response.status if response else 'Unknown'}")
            except Exception as e:
                print(f"Navigation error: {e}, but continuing anyway...")
            
            # Check for redirects or blocks
            current_url = self.page.url
            if '/login' in current_url.lower():
                print("Redirected to login page. Site requires authentication.")
                return {}
                
            # Get page HTML content after JavaScript has executed
            try:
                # Make sure page is stable before getting content
                await self.page.wait_for_load_state('domcontentloaded', timeout=30000)
                html_content = await self.page.content()
                print("Successfully retrieved page content")
            except Exception as e:
                print(f"Error getting page content: {e}")
                # Try again with a simple approach
                await asyncio.sleep(5)
                html_content = await self.page.content()
            soup = BeautifulSoup(html_content, 'html.parser')
            
            # Take a screenshot at this point
            screenshot_path = os.path.join(self.output_dir, "kb_page_screenshot.png")
            await self.page.screenshot(path=screenshot_path)
            print(f"Saved screenshot to {screenshot_path}")
            
            modules = {}
            
            # Look for the sidebar navigation structure
            sidebar = None
            potential_sidebars = [
                soup.find('aside'),
                soup.find('div', class_='sidebar'),
                soup.find('div', class_='kb-sidebar'),
                soup.find('div', class_='knowledge-base'),
                soup.find('div', class_='kb-categories'),
                soup.find('nav'),
                soup.find('div', id='sidebar')
            ]
            
            for potential in potential_sidebars:
                if potential:
                    sidebar = potential
                    break
            
            if not sidebar:
                # Fallback: try alternative methods
                print("Trying alternative method to find modules...")
                
                # Try using Playwright's element selectors directly
                try:
                    # Look for section headers
                    for heading_selector in ['h2', 'h3', 'h4']:
                        headings = await self.page.query_selector_all(heading_selector)
                        
                        for heading in headings:
                            # Get heading text
                            module_name = await heading.text_content()
                            module_name = module_name.strip()
                            
                            # Skip if too short or is a common heading
                            if len(module_name) < 3 or module_name.lower() in ['menu', 'search', 'login']:
                                continue
                            
                            # Find links near this heading
                            parent_element = await heading.evaluate('node => node.parentElement')
                            links = await self.page.query_selector_all(f"xpath=//h2[contains(text(), '{module_name}')]/following-sibling::*/a | //h3[contains(text(), '{module_name}')]/following-sibling::*/a")
                            
                            article_urls = []
                            for link in links:
                                href = await link.get_attribute('href')
                                if href and '/knowledge-base/' in href:
                                    link_text = await link.text_content()
                                    if len(link_text.strip()) > 3:
                                        article_urls.append({
                                            'title': link_text.strip(),
                                            'url': urljoin(self.base_domain, href)
                                        })
                            
                            if article_urls:
                                modules[module_name] = article_urls
                                
                except Exception as e:
                    print(f"Error finding modules via Playwright selectors: {e}")
                
                # If still no modules found, try extracting from HTML content
                if not modules:
                    for heading in soup.find_all(['h2', 'h3', 'h4']):
                        module_name = heading.get_text(strip=True)
                        
                        # Skip if too short or is a common heading
                        if len(module_name) < 3 or module_name.lower() in ['menu', 'search', 'login']:
                            continue
                        
                        # Find links near this heading
                        parent = heading.parent
                        if parent:
                            links = parent.find_all('a', href=True)
                            article_urls = []
                            
                            for link in links:
                                href = link['href']
                                if '/knowledge-base/' in href and href != self.base_url:
                                    full_url = urljoin(self.base_domain, href)
                                    article_urls.append({
                                        'title': link.get_text(strip=True),
                                        'url': full_url
                                    })
                            
                            if article_urls:
                                modules[module_name] = article_urls
            else:
                # Parse the sidebar structure
                # Look for expandable sections (modules)
                sections = sidebar.find_all(['div', 'li', 'section'])
                
                for section in sections:
                    # Try to find module title
                    title_elem = section.find(['h2', 'h3', 'h4', 'span', 'a'])
                    if not title_elem:
                        continue
                    
                    module_name = title_elem.get_text(strip=True)
                    
                    # Skip if too short
                    if len(module_name) < 3:
                        continue
                    
                    # Find all article links within this section
                    links = section.find_all('a', href=True)
                    article_urls = []
                    
                    for link in links:
                        href = link['href']
                        if '/knowledge-base/' in href and href != self.base_url:
                            full_url = urljoin(self.base_domain, href)
                            article_title = link.get_text(strip=True)
                            
                            if article_title and len(article_title) > 3:
                                article_urls.append({
                                    'title': article_title,
                                    'url': full_url
                                })
                    
                    if article_urls:
                        modules[module_name] = article_urls
            
            # If no modules found, get all links as a single "General" module
            if not modules:
                print("No clear module structure found. Collecting all articles...")
                
                # Try to find all links using Playwright
                try:
                    # Try various selectors that might contain article links
                    selectors = [
                        "//div[contains(@class, 'kb-articles')]//a",
                        "//div[contains(@class, 'articles-list')]//a",
                        "//div[contains(@class, 'knowledge-base-content')]//a",
                        "//main//a",
                        "//div[@id='content']//a",
                        "//a[contains(@href, 'knowledge-base') and string-length(text()) > 5]"
                    ]
                    
                    article_links = []
                    for selector in selectors:
                        try:
                            elements = await self.page.query_selector_all(selector)
                            if elements:
                                print(f"Found {len(elements)} potential article links with selector {selector}")
                                article_links.extend(elements)
                                break
                        except:
                            continue
                    
                    article_urls = []
                    for link in article_links:
                        try:
                            href = await link.get_attribute('href')
                            title = await link.text_content()
                            title = title.strip()
                            
                            # Skip if no href or title
                            if not href or not title:
                                continue
                                
                            # Check for knowledge base URLs
                            if any(pattern in href for pattern in ['/knowledge-base/', '/kb/', '/article/', '/doc/']):
                                # Skip unwanted URLs
                                if any(unwanted in href.lower() for unwanted in ['login', 'admin', 'wp-', '/tag/', '/category/']):
                                    continue
                                
                                if len(title) > 3:
                                    article_urls.append({
                                        'title': title,
                                        'url': urljoin(self.base_domain, href)
                                    })
                        except Exception as e:
                            print(f"Error processing link: {e}")
                    
                    # Remove duplicates and filter out unwanted URLs
                    unique_articles = []
                    seen_urls = set()
                    for article in article_urls:
                        url = article['url']
                        if url not in seen_urls and not any(skip in url.lower() for skip in ['login', 'admin', 'wp-', '?s=']):
                            unique_articles.append(article)
                            seen_urls.add(url)
                    
                    if unique_articles:
                        modules['General'] = unique_articles
                    
                except Exception as e:
                    print(f"Error collecting articles via Playwright: {e}")
                
                # If no articles found through Playwright, try with BeautifulSoup
                if not modules:
                    all_links = soup.find_all('a', href=True)
                    article_urls = []
                    
                    for link in all_links:
                        href = link['href']
                        if any(pattern in href for pattern in ['/knowledge-base/', '/kb/', '/article/', '/doc/']):
                            if href != self.base_url and not href.endswith('knowledge-base/'):
                                full_url = urljoin(self.base_domain, href)
                                article_title = link.get_text(strip=True)
                                
                                if article_title and len(article_title) > 3:
                                    article_urls.append({
                                        'title': article_title,
                                        'url': full_url
                                    })
                    
                    # Remove duplicates and filter
                    unique_articles = []
                    seen_urls = set()
                    for article in article_urls:
                        url = article['url']
                        if url not in seen_urls and not any(skip in url.lower() for skip in ['login', 'admin', 'wp-', '?s=']):
                            unique_articles.append(article)
                            seen_urls.add(url)
                    
                    if unique_articles:
                        modules['General'] = unique_articles
                    else:
                        print("No articles found. The site may be blocking scraping attempts.")
            
            # Print summary
            print(f"\nFound {len(modules)} modules:")
            for module_name, articles in modules.items():
                print(f"  • {module_name}: {len(articles)} articles")
            
            return modules
            
        except Exception as e:
            print(f"Error fetching modules: {e}")
            return {}
            
    async def scrape_article(self, article_url, article_title, module_folder):
        """Scrape a single article"""
        if article_url in self.scraped_urls:
            return
        
        try:
            print(f"  Scraping: {article_title}")
            
            # Navigate to the article
            try:
                print(f"    Navigating to article URL...")
                response = await self.page.goto(article_url, wait_until='load', timeout=60000)
                
                # Wait for network to be idle and any potential redirects/scripts to complete
                print(f"    Waiting for article page to stabilize...")
                await self.page.wait_for_load_state('networkidle', timeout=60000)
                
                # Additional waiting to ensure page is fully loaded
                await asyncio.sleep(5 + random.random() * 2)
                
                print(f"    Article navigation complete. Status: {response.status if response else 'Unknown'}")
            except Exception as e:
                print(f"    Article navigation error: {e}, but continuing anyway...")
            
            # Extract title from page if not provided
            if not article_title or article_title == "Untitled":
                try:
                    title_elem = await self.page.query_selector('h1')
                    if title_elem:
                        article_title = await title_elem.text_content()
                        article_title = article_title.strip()
                    else:
                        title_elem = await self.page.query_selector('title')
                        if title_elem:
                            article_title = await title_elem.text_content()
                            article_title = article_title.strip()
                except:
                    article_title = "Untitled"
            
            # Create article folder
            safe_title = self.sanitize_filename(article_title)
            article_folder = os.path.join(module_folder, safe_title)
            
            if not os.path.exists(article_folder):
                os.makedirs(article_folder)
            
            # Get HTML after JavaScript has executed
            try:
                # Make sure page is stable before getting content
                await self.page.wait_for_load_state('domcontentloaded', timeout=30000)
                html_content = await self.page.content()
                print("    Successfully retrieved article page content")
            except Exception as e:
                print(f"    Error getting article page content: {e}")
                # Try again with a simple approach
                await asyncio.sleep(3)
                html_content = await self.page.content()
                
            soup = BeautifulSoup(html_content, 'html.parser')
            
            # Extract main content
            # Try to find the article content container
            content_div = (
                soup.find('article') or 
                soup.find('div', class_='entry-content') or
                soup.find('div', class_='article-content') or
                soup.find('div', class_='content') or
                soup.find('main')
            )
            
            if not content_div:
                # Fallback: get main content area
                content_div = soup.find('body')
            
            # Extract text content
            text_content = []
            text_content.append(f"Title: {article_title}\n")
            text_content.append(f"URL: {article_url}\n")
            text_content.append("=" * 80 + "\n\n")
            
            if content_div:
                # Get all text elements in order
                for elem in content_div.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'p', 'li', 'div', 'span']):
                    text = elem.get_text(strip=True)
                    
                    # Filter out navigation, short snippets, and common UI text
                    if text and len(text) > 15:
                        if not any(skip in text.lower() for skip in ['cookie', 'login', 'search', 'menu', '©', 'copyright']):
                            # Add proper formatting based on element type
                            if elem.name in ['h1', 'h2', 'h3']:
                                text_content.append(f"\n{'#' * int(elem.name[1])} {text}\n\n")
                            elif elem.name == 'li':
                                text_content.append(f"  • {text}\n")
                            else:
                                text_content.append(f"{text}\n\n")
            
            # Save text content
            text_file = os.path.join(article_folder, "article.txt")
            with open(text_file, 'w', encoding='utf-8') as f:
                f.writelines(text_content)
            
            print(f"    + Saved text content")
            
            # Download images
            images = []
            if content_div:
                img_tags = content_div.find_all('img')
                
                if img_tags:
                    print(f"    Found {len(img_tags)} images")
                    
                    for img in img_tags:
                        img_url = img.get('src') or img.get('data-src') or img.get('data-lazy-src')
                        if img_url:
                            filename = await self.download_image(img_url, article_folder)
                            if filename:
                                images.append(filename)
            
            # Take a screenshot of the article
            screenshot_file = os.path.join(article_folder, "page_screenshot.png")
            await self.page.screenshot(path=screenshot_file)
            print(f"    + Saved page screenshot")
            
            # Save metadata
            metadata = {
                'title': article_title,
                'url': article_url,
                'images': images,
                'scraped_at': time.strftime('%Y-%m-%d %H:%M:%S')
            }
            
            meta_file = os.path.join(article_folder, "metadata.json")
            with open(meta_file, 'w', encoding='utf-8') as f:
                json.dump(metadata, f, indent=2)
            
            self.scraped_urls.add(article_url)
            print(f"    + Article scraped successfully\n")
            
            # Be polite - add delay before next request
            await asyncio.sleep(2 + random.random() * 3)
            
        except Exception as e:
            print(f"    ! Error scraping article: {e}\n")
    
    async def scrape_all(self):
        """Main scraping function"""
        print("=" * 80)
        print("Contractor Foreman Knowledge Base Scraper (Playwright Version)")
        print("=" * 80)
        
        # Initialize Playwright and Browser
        await self.initialize()
        
        self.create_folder_structure()
        
        # Get all modules and their articles
        modules = await self.get_modules_and_articles()
        
        if not modules:
            print("No modules or articles found!")
            return
        
        # Scrape each module
        total_articles = sum(len(articles) for articles in modules.values())
        current_article = 0
        
        for module_name, articles in modules.items():
            print(f"\n{'='*80}")
            print(f"MODULE: {module_name} ({len(articles)} articles)")
            print(f"{'='*80}\n")
            
            # Create module folder
            safe_module_name = self.sanitize_filename(module_name)
            module_folder = os.path.join(self.output_dir, safe_module_name)
            
            if not os.path.exists(module_folder):
                os.makedirs(module_folder)
            
            # Save module info
            module_info = {
                'module_name': module_name,
                'article_count': len(articles),
                'articles': [{'title': a['title'], 'url': a['url']} for a in articles]
            }
            
            module_info_file = os.path.join(module_folder, "_module_info.json")
            with open(module_info_file, 'w', encoding='utf-8') as f:
                json.dump(module_info, f, indent=2)
            
            # Scrape each article in this module
            for idx, article in enumerate(articles, 1):
                current_article += 1
                print(f"[{current_article}/{total_articles}] {module_name} - Article {idx}/{len(articles)}")
                await self.scrape_article(article['url'], article['title'], module_folder)
        
        print("\n" + "=" * 80)
        print(f"SUCCESS: Scraping completed!")
        print(f"  * Total modules: {len(modules)}")
        print(f"  * Total articles scraped: {len(self.scraped_urls)}")
        print(f"  * Output directory: {os.path.abspath(self.output_dir)}")
        print("=" * 80)


async def main():
    scraper = ContractorForemanPlaywrightScraper()
    try:
        await scraper.scrape_all()
    finally:
        # Make sure to close the browser
        await scraper.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
