import time
import os
import re
import json
import requests
from pathlib import Path

try:
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.chrome.options import Options
    SELENIUM_AVAILABLE = True
except ImportError:
    SELENIUM_AVAILABLE = False

class ContractorForemanScraper:
    def __init__(self):
        self.output_dir = "contractor_foreman_kb"
        self.scraped_urls = set()
        self.driver = None
        self.session = requests.Session()
        
    def setup_driver(self):
        """Setup Chrome with user's existing profile"""
        try:
            print("Setting up browser with your Chrome profile...")
            
            options = Options()
            
            # Use your existing Chrome profile to inherit cookies/sessions
            # This makes it appear as your normal browsing
            user_data_dir = os.path.expanduser("~") + "\\AppData\\Local\\Google\\Chrome\\User Data"
            
            # Create a separate profile for scraping to avoid conflicts
            options.add_argument(f'--user-data-dir={user_data_dir}')
            options.add_argument('--profile-directory=Default')
            
            # Keep it visible
            options.add_argument('--start-maximized')
            
            try:
                self.driver = webdriver.Chrome(options=options)
            except Exception as e:
                print(f"Failed with profile. Trying without...")
                # Fallback: no profile
                options = Options()
                options.add_argument('--start-maximized')
                
                try:
                    self.driver = webdriver.Chrome(options=options)
                except:
                    from selenium.webdriver.chrome.service import Service
                    from webdriver_manager.chrome import ChromeDriverManager
                    service = Service(ChromeDriverManager().install())
                    self.driver = webdriver.Chrome(service=service, options=options)
            
            print("✓ Browser ready")
            return True
            
        except Exception as e:
            print(f"✗ Error: {e}")
            return False
    
    def create_folder_structure(self):
        os.makedirs(self.output_dir, exist_ok=True)
    
    def sanitize_filename(self, name):
        name = re.sub(r'[<>:"/\\|?*]', '', name)
        name = name.strip().replace(' ', '_').replace('&', 'and')
        return name[:100]
    
    def download_image(self, img_url, article_folder):
        try:
            if not img_url or img_url.startswith('data:'):
                return None
                
            if not img_url.startswith('http'):
                if img_url.startswith('//'):
                    img_url = 'https:' + img_url
                elif img_url.startswith('/'):
                    img_url = 'https://kb.contractorforeman.com' + img_url
            
            if any(skip in img_url.lower() for skip in ['logo', 'icon', 'avatar', 'btn']):
                return None
            
            # Get cookies from browser
            cookies = {c['name']: c['value'] for c in self.driver.get_cookies()}
            
            response = self.session.get(img_url, timeout=15, cookies=cookies, headers={
                'User-Agent': self.driver.execute_script("return navigator.userAgent;"),
                'Referer': self.driver.current_url
            })
            response.raise_for_status()
            
            filename = os.path.basename(img_url.split('?')[0])
            if not filename or '.' not in filename:
                ext = 'jpg'
                if 'png' in response.headers.get('content-type', ''):
                    ext = 'png'
                filename = f"img_{abs(hash(img_url))}.{ext}"
            
            img_path = os.path.join(article_folder, filename)
            with open(img_path, 'wb') as f:
                f.write(response.content)
            
            return filename
            
        except:
            return None
    
    def interactive_mode(self):
        """Let user browse and we scrape what they visit"""
        print("\n" + "="*80)
        print("🌐 INTERACTIVE BROWSING MODE")
        print("="*80)
        print("\nThis mode lets YOU browse normally while the script saves articles.")
        print("\nInstructions:")
        print("  1. Browser will open - it's YOUR normal Chrome")
        print("  2. Navigate to: https://kb.contractorforeman.com/knowledge-base/")
        print("  3. Solve any CAPTCHA/verification manually")
        print("  4. Browse articles normally - click on any article")
        print("  5. Script will automatically save each article you visit")
        print("  6. Press Ctrl+C in terminal when done")
        print("\nPress ENTER to start...")
        print("="*80)
        input()
        
        # Open browser
        print("\n✓ Browser opened")
        print("Navigate to the knowledge base and start browsing articles...")
        print("I'll save every article you visit!\n")
        
        visited_articles = set()
        
        try:
            while True:
                time.sleep(2)  # Check every 2 seconds
                
                current_url = self.driver.current_url
                
                # Check if it's a KB article
                if '/knowledge-base/' in current_url and current_url not in visited_articles:
                    # Skip the main page
                    if current_url.endswith('/knowledge-base/') or current_url.endswith('/knowledge-base'):
                        continue
                    
                    visited_articles.add(current_url)
                    
                    # Extract article
                    print(f"\n📄 Found article: {self.driver.title}")
                    self.save_current_article()
                    print(f"   ✅ Saved! Total articles: {len(visited_articles)}")
                
        except KeyboardInterrupt:
            print(f"\n\n✓ Stopped. Saved {len(visited_articles)} articles.")
    
    def save_current_article(self):
        """Save the currently open article"""
        try:
            url = self.driver.current_url
            title = self.driver.title
            
            # Determine module (try to extract from breadcrumbs or URL)
            module_name = "General"
            try:
                # Look for breadcrumb or category
                breadcrumbs = self.driver.find_elements(By.CSS_SELECTOR, ".breadcrumb a, [class*='breadcrumb'] a")
                if len(breadcrumbs) > 1:
                    module_name = breadcrumbs[-2].text.strip()
            except:
                pass
            
            # Create folders
            safe_module = self.sanitize_filename(module_name)
            safe_title = self.sanitize_filename(title)
            
            module_folder = os.path.join(self.output_dir, safe_module)
            article_folder = os.path.join(module_folder, safe_title)
            os.makedirs(article_folder, exist_ok=True)
            
            # Extract text
            text_lines = [
                f"Title: {title}\n",
                f"URL: {url}\n",
                f"Module: {module_name}\n",
                "=" * 80 + "\n\n"
            ]
            
            # Get content
            try:
                content = self.driver.execute_script("""
                    var main = document.querySelector('article') || 
                               document.querySelector('main') ||
                               document.querySelector('[role="main"]') ||
                               document.querySelector('.content') ||
                               document.body;
                    
                    var result = '';
                    var elements = main.querySelectorAll('h1,h2,h3,h4,h5,p,li,span,div');
                    
                    elements.forEach(function(el) {
                        var text = el.innerText.trim();
                        if (text && text.length > 15 && !text.includes('©') && !text.includes('Login')) {
                            result += text + '\\n\\n';
                        }
                    });
                    
                    return result;
                """)
                
                if content:
                    text_lines.append(content)
            except:
                text_lines.append(self.driver.find_element(By.TAG_NAME, "body").text)
            
            # Save text
            with open(os.path.join(article_folder, "article.txt"), 'w', encoding='utf-8') as f:
                f.writelines(text_lines)
            
            # Get images
            images = []
            try:
                imgs = self.driver.find_elements(By.TAG_NAME, "img")
                for img in imgs:
                    try:
                        if img.size.get('width', 0) > 100 and img.size.get('height', 0) > 100:
                            src = img.get_attribute('src') or img.get_attribute('data-src')
                            if src:
                                fname = self.download_image(src, article_folder)
                                if fname:
                                    images.append(fname)
                    except:
                        continue
            except:
                pass
            
            # Save metadata
            with open(os.path.join(article_folder, "metadata.json"), 'w', encoding='utf-8') as f:
                json.dump({
                    'title': title,
                    'url': url,
                    'module': module_name,
                    'images': images,
                    'scraped_at': time.strftime('%Y-%m-%d %H:%M:%S')
                }, f, indent=2)
            
            self.scraped_urls.add(url)
            
        except Exception as e:
            print(f"   ⚠ Error saving: {e}")
    
    def batch_mode(self):
        """Get list of URLs first, then scrape"""
        print("\n" + "="*80)
        print("📋 BATCH MODE")
        print("="*80)
        print("\nStep 1: Collect article URLs")
        print("  1. Browser will open")
        print("  2. Navigate to: https://kb.contractorforeman.com/knowledge-base/")
        print("  3. Solve CAPTCHA if needed")
        print("  4. Scroll through the page to see all articles")
        print("  5. Press ENTER here when page is fully loaded")
        print("="*80)
        input()
        
        print("\nExtracting article links...")
        
        # Scroll to load all content
        last_height = self.driver.execute_script("return document.body.scrollHeight")
        while True:
            self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(2)
            new_height = self.driver.execute_script("return document.body.scrollHeight")
            if new_height == last_height:
                break
            last_height = new_height
        
        # Get all links
        all_links = self.driver.find_elements(By.TAG_NAME, "a")
        articles = []
        
        for link in all_links:
            try:
                href = link.get_attribute('href')
                text = link.text.strip()
                
                if href and '/knowledge-base/' in href and text:
                    if not href.endswith('/knowledge-base/') and not href.endswith('/knowledge-base'):
                        if href not in [a['url'] for a in articles]:
                            articles.append({
                                'title': text,
                                'url': href
                            })
            except:
                continue
        
        print(f"\n✅ Found {len(articles)} articles")
        
        if not articles:
            print("❌ No articles found. Make sure page is loaded.")
            return
        
        # Save list
        with open(os.path.join(self.output_dir, "_articles_list.json"), 'w', encoding='utf-8') as f:
            json.dump(articles, f, indent=2)
        
        print("\n" + "="*80)
        print("Step 2: Scrape articles")
        print("="*80)
        print(f"Ready to scrape {len(articles)} articles.")
        print("This will take some time. Press ENTER to start...")
        input()
        
        # Scrape each article
        for idx, article in enumerate(articles, 1):
            print(f"\n[{idx}/{len(articles)}] {article['title'][:60]}")
            
            try:
                self.driver.get(article['url'])
                time.sleep(3)  # Wait for load
                
                self.save_current_article()
                print("   ✅ Saved")
                
                time.sleep(2)  # Delay between requests
                
            except Exception as e:
                print(f"   ❌ Error: {e}")
        
        print(f"\n{'='*80}")
        print(f"✅ DONE! Scraped {len(self.scraped_urls)} articles")
        print(f"📂 Output: {os.path.abspath(self.output_dir)}")
        print(f"{'='*80}")
    
    def run(self):
        """Main function"""
        print("="*80)
        print("🚀 Contractor Foreman KB Scraper - Smart Mode")
        print("="*80)
        
        if not SELENIUM_AVAILABLE:
            print("❌ Install: pip install selenium webdriver-manager")
            return
        
        if not self.setup_driver():
            return
        
        self.create_folder_structure()
        
        print("\nChoose scraping mode:")
        print("  1. Interactive Mode - Browse articles yourself, script auto-saves")
        print("  2. Batch Mode - Get URLs once, then scrape automatically")
        
        choice = input("\nEnter choice (1 or 2): ").strip()
        
        try:
            if choice == "1":
                self.interactive_mode()
            else:
                self.batch_mode()
        except Exception as e:
            print(f"\n❌ Error: {e}")
            import traceback
            traceback.print_exc()
        finally:
            if self.driver:
                print("\nClosing browser in 5 seconds...")
                time.sleep(5)
                self.driver.quit()


if __name__ == "__main__":
    scraper = ContractorForemanScraper()
    scraper.run()