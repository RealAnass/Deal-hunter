import discord
from discord.ext import commands, tasks
import asyncio
import aiohttp
import json
import os
import re
from datetime import datetime, timedelta
import logging
from typing import Dict, List, Optional
import traceback
import urllib.parse
from bs4 import BeautifulSoup
try:
    import google.generativeai as genai
    GOOGLE_AI_AVAILABLE = True
except ImportError:
    genai = None
    GOOGLE_AI_AVAILABLE = False
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Bot configuration
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='!', intents=intents)

# File paths
USERS_FILE = 'users.json'
DEALS_FILE = 'deals.json'

# Environment variables
DISCORD_BOT_TOKEN = os.getenv('DISCORD_BOT_TOKEN')
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')
OLX_BASE_URL = os.getenv('OLX_BASE_URL', 'https://olx.com.eg')
DUBIZZLE_BASE_URL = os.getenv('DUBIZZLE_BASE_URL', 'https://dubizzle.com.eg')
SCRAPING_DELAY = float(os.getenv('SCRAPING_DELAY', '2'))

# In-memory storage
users_data = {}
deals_data = {}

# Gemini API DISABLED as requested
# gemini_model = None
# if GOOGLE_AI_AVAILABLE and GEMINI_API_KEY:
#     try:
#         genai.configure(api_key=GEMINI_API_KEY)
#         # Use the correct model name
#         gemini_model = genai.GenerativeModel('models/gemini-flash-latest')
#         logger.info("Gemini API initialized successfully")
#     except Exception as e:
#         logger.error(f"Error initializing Gemini API: {e}")
#         gemini_model = None
# else:
#     if not GOOGLE_AI_AVAILABLE:
#         logger.warning("Google Generative AI library not installed. Price analysis will be limited.")
#     elif not GEMINI_API_KEY:
#         logger.warning("Gemini API key not found. Price analysis will be limited.")

gemini_model = None
logger.info("Gemini API is DISABLED as requested")

# Load data on startup
def load_data():
    global users_data, deals_data
    try:
        if os.path.exists(USERS_FILE):
            with open(USERS_FILE, 'r', encoding='utf-8') as f:
                users_data = json.load(f)
        if os.path.exists(DEALS_FILE):
            with open(DEALS_FILE, 'r', encoding='utf-8') as f:
                deals_data = json.load(f)
    except Exception as e:
        logger.error(f"Error loading data: {e}")

# Save data
def save_users():
    try:
        with open(USERS_FILE, 'w', encoding='utf-8') as f:
            json.dump(users_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Error saving users: {e}")

def save_deals():
    try:
        with open(DEALS_FILE, 'w', encoding='utf-8') as f:
            json.dump(deals_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Error saving deals: {e}")

# Helper functions for deal analysis
async def get_market_price(item_name: str) -> Optional[float]:
    """
    Get market price using Gemini API
    """
    # Gemini API is now DISABLED
    return None
    
    # Original code when enabled:
    # if not gemini_model:
    #     return None
    # 
    # try:
    #     prompt = f"""
    #     ما هو السعر التقريبي في السوق المصري لـ "{item_name}"؟
    #     أجب بالسعر بالجنيه المصري فقط كرقم بدون عملة.
    #     إذا لم تكن متأكدًا، أجب بـ "غير متوفر".
    #     """
    #     
    #     # Run the API call in a separate thread to avoid blocking
    #     response = await asyncio.get_event_loop().run_in_executor(
    #         None, lambda: gemini_model.generate_content(prompt)
    #     )
    #     
    #     if response and response.text:
    #         # Extract price from response
    #         price_text = response.text.strip()
    #         if price_text and price_text != "غير متوفر":
    #             # Try to extract numeric value
    #             price_match = re.search(r'(\d+(?:\.\d+)?)', price_text)
    #             if price_match:
    #                 return float(price_match.group(1))
    # except Exception as e:
    #     logger.error(f"Error getting market price from Gemini: {e}")
    # 
    # return None

def analyze_deal_price(item_price: float, market_price: float) -> tuple:
    """
    Analyze deal quality based on price comparison
    Returns (rating, expected_profit, profit_percentage)
    """
    # Since Gemini is disabled, we'll show all deals as neutral
    # In the future, we could implement other price comparison methods
    return "🟡", 0, 0
    
    # Original code when enabled:
    # if market_price is None or market_price <= 0:
    #     return "🟡", 0, 0
    # 
    # discount_percentage = ((market_price - item_price) / market_price) * 100
    # 
    # if discount_percentage >= 30:
    #     rating = "🟢"
    # elif discount_percentage >= 10:
    #     rating = "🟡"
    # else:
    #     rating = "🔴"
    # 
    # expected_profit = market_price - item_price
    # profit_percentage = discount_percentage
    # 
    # return rating, expected_profit, profit_percentage

def is_scam_ad(ad_data: dict) -> bool:
    """
    Detect potential scam ads based on various criteria
    """
    title = ad_data.get('title', '').lower()
    description = ad_data.get('description', '').lower()
    price = ad_data.get('price', 0)
    
    # Check for suspiciously low prices
    if price <= 0:
        return True
    
    # Check for empty or repeated descriptions
    if not description or len(description.strip()) < 10:
        return True
    
    # Check for external payment requests
    scam_keywords = ['outside olx', 'bank transfer', 'western union', 'paypal', 'تحويل خارج olx']
    for keyword in scam_keywords:
        if keyword in title or keyword in description:
            return True
    
    return False

async def fetch_ad_details(ad_id: str, session, correct_url: str = None) -> dict:
    """
    Fetch detailed information for a specific ad
    """
    try:
        # Use the correct URL if provided, otherwise construct default
        url = correct_url if correct_url else f"{DUBIZZLE_BASE_URL}/en/item/{ad_id}/"
        logger.info(f"Fetching details for ad {ad_id} from {url}")
        
        async with session.get(url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }) as response:
            if response.status == 200:
                html = await response.text()
                soup = BeautifulSoup(html, 'html.parser')
                
                # Extract title
                title = f"Item {ad_id}"  # Default title
                title_elem = soup.find('h1')  # First h1 is usually the title
                if not title_elem:
                    title_elem = soup.find('title')
                
                if title_elem:
                    title = title_elem.get_text(strip=True)
                    if not title or len(title) < 3:
                        title = f"Item {ad_id}"
                
                # Extract price - look for elements containing EGP or numbers
                price = 0
                price_found = False
                
                # Method 1: Look for price in common Dubizzle price selectors
                # Try multiple common price classes used by Dubizzle
                price_selectors = [
                    {'class': '_24469da7'},  # Main price class
                    {'class': '_1f2a2b47'},  # Price value class (from your example)
                    {'class': 'price'},
                    {'class': 'amount'},
                    {'class': 'value'},
                    {'data-testid': 'price-display'},
                    {'aria-label': 'Price'}  # Price container (from your example)
                ]
                
                for selector in price_selectors:
                    if 'class' in selector:
                        price_elements = soup.find_all(class_=selector['class'])
                    else:
                        price_elements = soup.find_all(attrs=selector)
                    
                    for elem in price_elements:
                        price_text = elem.get_text(strip=True)
                        if price_text:
                            # Clean the text but preserve commas for thousands separator
                            clean_text = price_text.replace(' ', '')
                            logger.info(f"Examining price text: {price_text}")
                            
                            # Look for EGP amounts with various formats
                            # Handle formats like "EGP 2,000", "2,000 EGP", "E£ 2,000", etc.
                            egp_matches = [
                                re.search(r'(?:EGP|جنيه)\s*(\d[\d,]*\.?\d*)', price_text),
                                re.search(r'(\d[\d,]*\.?\d*)\s*(?:EGP|جنيه)', price_text),
                                re.search(r'(?:LE|E£)\s*(\d[\d,]*\.?\d*)', price_text),
                                re.search(r'(\d[\d,]*\.?\d*)\s*(?:LE|E£)', price_text),
                                re.search(r'[E£]\s*(\d[\d,]*\.?\d*)', price_text)
                            ]
                            
                            for match in egp_matches:
                                if match and match.group(1):
                                    try:
                                        # Remove commas and convert to float
                                        price_val = float(match.group(1).replace(',', ''))
                                        if price_val > 0 and price_val < 10000000:  # Reasonable price range
                                            price = price_val
                                            price_found = True
                                            logger.info(f"Found price {price} using method 1")
                                            break
                                    except Exception as e:
                                        logger.warning(f"Error parsing price from {match.group(1)}: {e}")
                                        continue
                            if price_found:
                                break
                    if price_found:
                        break
                
                # Method 2: Look for price in specific aria-label containers (your example)
                if not price_found:
                    # Look for div with aria-label="Price" containing span with price
                    price_containers = soup.find_all('div', attrs={'aria-label': 'Price'})
                    for container in price_containers:
                        # Look for span children with price values
                        spans = container.find_all('span')
                        for span in spans:
                            price_text = span.get_text(strip=True)
                            if price_text:
                                # Handle format like "EGP 2,000"
                                egp_match = re.search(r'(?:EGP|جنيه)\s*(\d[\d,]*)', price_text)
                                if egp_match:
                                    try:
                                        price_val = float(egp_match.group(1).replace(',', ''))
                                        if price_val > 0 and price_val < 10000000:
                                            price = price_val
                                            price_found = True
                                            logger.info(f"Found price {price} using aria-label method")
                                            break
                                    except Exception as e:
                                        logger.warning(f"Error parsing price from aria-label: {e}")
                                        continue
                            if price_found:
                                break
                        if price_found:
                            break
                
                # Method 3: Look for price in meta tags or structured data
                if not price_found:
                    # Look for itemprop price
                    meta_prices = soup.find_all(attrs={'itemprop': 'price'})
                    for meta in meta_prices:
                        price_content = meta.get('content') or meta.get_text(strip=True)
                        if price_content:
                            price_match = re.search(r'(\d[\d\s]*\.?\d*)', price_content.replace(',', ''))
                            if price_match:
                                try:
                                    price_val = float(price_match.group(1).replace(',', ''))
                                    if price_val > 0 and price_val < 10000000:
                                        price = price_val
                                        price_found = True
                                        logger.info(f"Found price {price} using meta tags")
                                        break
                                except:
                                    continue
                
                # Method 3: Look for price in script tags (JSON-LD or inline data)
                if not price_found:
                    scripts = soup.find_all('script', type='application/ld+json')
                    for script in scripts:
                        if script.string:
                            try:
                                import json
                                data = json.loads(script.string)
                                if isinstance(data, dict) and 'offers' in data:
                                    offer = data['offers']
                                    if isinstance(offer, dict) and 'price' in offer:
                                        price_val = float(offer['price'])
                                        if price_val > 0 and price_val < 10000000:
                                            price = price_val
                                            price_found = True
                                            logger.info(f"Found price {price} using JSON-LD")
                                            break
                            except:
                                continue
                
                # Method 4: General search in text with improved patterns
                if not price_found:
                    # Find all text elements with potential prices
                    text_elements = soup.find_all(text=re.compile(r'(?:EGP|جنيه|LE|E£|\d{3,})', re.IGNORECASE))
                    for text_elem in text_elements:
                        parent = text_elem.parent if hasattr(text_elem, 'parent') else None
                        if parent:
                            price_text = str(text_elem)
                            # More comprehensive price pattern matching
                            price_patterns = [
                                r'(?:EGP|جنيه)[^\d]{0,5}(\d[\d\s]*\.?\d*)',
                                r'(\d[\d\s]*\.?\d*)[^a-zA-Z]{0,5}(?:EGP|جنيه)',
                                r'(?:LE|E£)[^\d]{0,5}(\d[\d\s]*\.?\d*)',
                                r'(\d[\d\s]*\.?\d*)[^a-zA-Z]{0,5}(?:LE|E£)',
                                r'[E£]\s*(\d[\d\s]*\.?\d*)'
                            ]
                            
                            for pattern in price_patterns:
                                match = re.search(pattern, price_text.replace(',', ''), re.IGNORECASE)
                                if match and match.group(1):
                                    try:
                                        price_val = float(match.group(1).replace(',', ''))
                                        # More reasonable range check for Egyptian prices
                                        if price_val >= 50 and price_val < 10000000:
                                            price = price_val
                                            price_found = True
                                            logger.info(f"Found price {price} using general text search")
                                            break
                                    except:
                                        continue
                            if price_found:
                                break
                
                # Method 5: Last resort - look for large numbers that might be prices
                if not price_found:
                    # Look for numbers that are likely to be prices (3+ digits)
                    number_matches = soup.find_all(text=re.compile(r'\d{3,}[\d\s]*'))
                    for match in number_matches:
                        text = str(match).strip()
                        # Check if it looks like a price (not too long, reasonable range)
                        if len(text) <= 10:  # Not too long
                            number_match = re.search(r'(\d[\d\s]*\.?\d*)', text.replace(',', ''))
                            if number_match:
                                try:
                                    price_val = float(number_match.group(1).replace(',', ''))
                                    # Assume prices between 50 and 10 million EGP
                                    if price_val >= 50 and price_val < 10000000:
                                        price = price_val
                                        price_found = True
                                        logger.info(f"Found price {price} using last resort method")
                                        break
                                except:
                                    continue
                
                # Extract location
                location = "Egypt"
                location_elements = soup.find_all(class_=re.compile(r'location|place|city|area', re.I))
                if not location_elements:
                    location_elements = soup.find_all(text=re.compile(r'Cairo|Giza|Alexandria|القاهرة|الجيزة|الإسكندرية', re.IGNORECASE))
                
                if location_elements:
                    location_text = location_elements[0].get_text(strip=True) if hasattr(location_elements[0], 'get_text') else str(location_elements[0]).strip()
                    if location_text and len(location_text) > 1 and location_text != location:
                        location = location_text
                
                # Extract description
                description = ""
                desc_elements = soup.find_all('p') + soup.find_all('div')
                for elem in desc_elements:
                    # Look for description-like content
                    text = elem.get_text(strip=True)
                    if len(text) > 50 and len(text) < 2000:  # Reasonable description length
                        description = text
                        break
                
                return {
                    'id': ad_id,
                    'title': title,
                    'price': price,
                    'location': location,
                    'url': url,
                    'description': description[:500],  # Limit description length
                    'timestamp': datetime.now().isoformat()
                }
            else:
                logger.warning(f"Failed to fetch ad {ad_id}, status: {response.status}")
    except Exception as e:
        logger.error(f"Error fetching ad {ad_id} details: {e}")
        logger.error(traceback.format_exc())
    
    # Return basic info if detailed fetch fails
    return {
        'id': ad_id,
        'title': f"Item {ad_id}",
        'price': 0,
        'location': "Egypt",
        'url': correct_url if correct_url else f"{DUBIZZLE_BASE_URL}/en/item/{ad_id}/",
        'description': '',
        'timestamp': datetime.now().isoformat()
    }

async def scrape_olx_search(query: str) -> List[dict]:
    """
    Scrape Dubizzle Egypt for items matching the query
    """
    try:
        # Replace spaces with hyphens for Dubizzle search URLs
        formatted_query = query.replace(' ', '-')
        urls_to_try = [
            f"{DUBIZZLE_BASE_URL}/en/ads/q-{urllib.parse.quote(formatted_query)}/",
        ]
        
        async with aiohttp.ClientSession() as session:
            for url in urls_to_try:
                logger.info(f"Trying Dubizzle search URL: {url}")
                
                try:
                    async with session.get(url, headers={
                        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
                    }) as response:
                        logger.info(f"Response status for search: {response.status}")
                        
                        if response.status == 200:
                            html = await response.text()
                            soup = BeautifulSoup(html, 'html.parser')
                            
                            # Check if this looks like a valid Dubizzle page
                            title = soup.find('title')
                            if title and 'dubizzle' in title.text.lower():
                                ads = []
                                ad_ids_found = set()  # Track found IDs to avoid duplicates
                                
                                # Method 1: Extract ad data from links with the correct pattern
                                ad_links = soup.find_all('a', href=True)
                                for link in ad_links:
                                    href = link.get('href')
                                    # Look for the correct ad link pattern
                                    # Pattern: /en/ad/{title}-ID{number}.html
                                    ad_id_match = re.search(r'-ID(\d+)\.html$', href)
                                    
                                    if ad_id_match:
                                        ad_id = ad_id_match.group(1)
                                        if ad_id not in ad_ids_found and len(ad_id) >= 6:
                                            ad_ids_found.add(ad_id)
                                            # Construct the correct URL
                                            full_url = f"{DUBIZZLE_BASE_URL}{href}" if href.startswith('/') else href
                                            ads.append({
                                                'id': ad_id,
                                                'title': f"Item {ad_id}",
                                                'price': 0,
                                                'location': "Egypt",
                                                'url': full_url,
                                                'description': '',
                                                'timestamp': datetime.now().isoformat()
                                            })
                                
                                # Method 2: Extract ad data from the JavaScript in the page
                                scripts = soup.find_all('script')
                                
                                # Look for ad IDs in script tags
                                for script in scripts:
                                    if script.string:
                                        # Pattern 1: Look for ad_ids arrays in dataLayer
                                        ad_id_matches = re.findall(r'"(\d{6,})"', script.string)
                                        for ad_id in ad_id_matches:
                                            if ad_id not in ad_ids_found and len(ad_id) >= 6:  # Valid ad IDs are usually longer
                                                ad_ids_found.add(ad_id)
                                                ads.append({
                                                    'id': ad_id,
                                                    'title': f"Item {ad_id}",
                                                    'price': 0,
                                                    'location': "Egypt",
                                                    'url': f"{DUBIZZLE_BASE_URL}/en/item/{ad_id}/",
                                                    'description': '',
                                                    'timestamp': datetime.now().isoformat()
                                                })
                                
                                # Method 3: Look for data attributes in HTML elements
                                # Look for elements with data-id attributes
                                data_id_elements = soup.find_all(attrs={'data-id': True})
                                for element in data_id_elements:
                                    ad_id = element.get('data-id')
                                    if ad_id and ad_id not in ad_ids_found and len(ad_id) >= 6:
                                        ad_ids_found.add(ad_id)
                                        ads.append({
                                            'id': ad_id,
                                            'title': f"Item {ad_id}",
                                            'price': 0,
                                            'location': "Egypt",
                                            'url': f"{DUBIZZLE_BASE_URL}/en/item/{ad_id}/",
                                            'description': '',
                                            'timestamp': datetime.now().isoformat()
                                        })
                                
                                logger.info(f"Found {len(ad_ids_found)} potential ad containers")
                                
                                # Remove duplicates while preserving order
                                seen_ids = set()
                                unique_ads = []
                                for ad in ads:
                                    if ad['id'] not in seen_ids:
                                        seen_ids.add(ad['id'])
                                        unique_ads.append(ad)
                                
                                # Limit to reasonable number of ads
                                final_ads = unique_ads[:20]
                                
                                # Try to fetch detailed information for each ad
                                detailed_ads = []
                                for ad in final_ads:
                                    detailed_ad = await fetch_ad_details(ad['id'], session, ad['url'])  # Pass the correct URL
                                    detailed_ads.append(detailed_ad)
                                    # Small delay to be respectful
                                    await asyncio.sleep(0.1)
                                
                                # Respectful delay
                                await asyncio.sleep(SCRAPING_DELAY)
                                logger.info(f"Successfully extracted {len(detailed_ads)} ads")
                                return detailed_ads
                            else:
                                logger.warning(f"Page doesn't look like Dubizzle: {title.text if title else 'No title'}")
                        elif response.status == 404:
                            logger.warning(f"URL returned 404: {url}")
                            continue  # Try next URL
                        else:
                            logger.error(f"Failed to fetch Dubizzle search results: {response.status}")
                            # Log response headers for debugging
                            logger.error(f"Response headers: {response.headers}")
                            
                except Exception as e:
                    logger.error(f"Error with URL {url}: {e}")
                    logger.error(traceback.format_exc())
                    continue  # Try next URL
                    
            logger.error("All URL patterns failed for search")
            return []
    except Exception as e:
        logger.error(f"Error scraping Dubizzle search: {e}")
        logger.error(traceback.format_exc())
        return []

async def scrape_olx_category(category: str) -> List[dict]:
    """
    Scrape Dubizzle Egypt for items in a specific category
    """
    # Map categories to search terms using the correct URL pattern
    category_search_map = {
        'gpu': 'graphics card',
        'cpu': 'processor',
        'pc': 'desktop computer',
        'لابتوب': 'laptop',
        'موبايل': 'mobile phone',
        'بلايستيشن': 'playstation',
        'عربية': 'car',
        'شقة': 'apartment'
    }
    
    search_query = category_search_map.get(category.lower(), category.lower())
    
    # Just use the search function since category browsing isn't working well
    # Don't URL encode spaces as %20, let urllib handle it
    return await scrape_olx_search(search_query)

# Deal processing
async def process_deal(ad_data: dict) -> Optional[dict]:
    """
    Process a deal and determine if it's worth sending to users
    """
    try:
        # Check for scams first
        if is_scam_ad(ad_data):
            return None
        
        # Get market price for comparison (now disabled)
        market_price = await get_market_price(ad_data['title'])
        
        # Analyze deal quality (all deals shown as neutral since Gemini is disabled)
        rating, expected_profit, profit_percentage = analyze_deal_price(
            ad_data['price'], market_price
        )
        
        # Since Gemini is disabled, we'll show all non-scam deals
        # Previously: Only send good deals (🟢 or 🟡)
        # if rating == "🔴":
        #     return None
        
        # Add our analysis to the deal data
        deal_data = ad_data.copy()
        deal_data['rating'] = rating
        deal_data['market_price'] = market_price
        deal_data['expected_profit'] = expected_profit
        deal_data['profit_percentage'] = profit_percentage
        deal_data['timestamp'] = datetime.now().isoformat()
        
        return deal_data
    except Exception as e:
        logger.error(f"Error processing deal: {e}")
        return None

# Send DM to interested users
async def send_deal_to_users(deal_data: dict):
    """
    Send deal notification to users who are interested
    """
    try:
        ad_id = deal_data.get('id')
        if not ad_id:
            return
            
        # Check if we've already sent this deal
        if ad_id in deals_data:
            return
            
        # Store the deal
        deals_data[ad_id] = deal_data
        save_deals()
        
        # Check which users are interested in this deal
        for user_id, user_prefs in users_data.items():
            try:
                # Skip users who disabled DMs
                if not user_prefs.get('dm_enabled', False):
                    continue
                
                # Check if user is interested in this item/category
                interest = user_prefs.get('interest', '').lower()
                item_title = deal_data.get('title', '').lower()
                
                if interest and interest not in item_title:
                    continue
                
                # Check price limit if set
                max_price = user_prefs.get('max_price')
                if max_price and deal_data.get('price', 0) > max_price:
                    continue
                
                # Check location if set
                preferred_location = user_prefs.get('location', '').lower()
                ad_location = deal_data.get('location', '').lower()
                if preferred_location and preferred_location not in ad_location:
                    continue
                
                # Send DM to user
                user = await bot.fetch_user(int(user_id))
                if user:
                    message = f"""🔥 صفقة على مزاجك!

الحاجة: {deal_data.get('title', 'N/A')}
السعر: {deal_data.get('price', 'N/A')} جنيه
سعر السوق: غير متوفر (تحليل الأسعار معطل مؤقتاً)
التصنيف: ⚪ (تحليل الأسعار معطل مؤقتاً)
المكان: {deal_data.get('location', 'N/A')}

الرابط: {deal_data.get('url', 'N/A')}

ملحوظة: إلحق، الصفقات دي بتطير"""

                    await user.send(message)
                    
            except Exception as e:
                logger.error(f"Error sending DM to user {user_id}: {e}")
                
    except Exception as e:
        logger.error(f"Error in send_deal_to_users: {e}")

# Background task to monitor deals
@tasks.loop(minutes=30)  # Check every 30 minutes
async def monitor_deals():
    """
    Background task to continuously monitor for new deals
    """
    try:
        logger.info("Starting deal monitoring cycle...")
        
        # Use popular search terms with the correct URL pattern
        search_terms = ['mobile phone', 'laptop', 'gpu', 'car']
        
        for term in search_terms:
            try:
                ads = await scrape_olx_search(term)
                for ad in ads:
                    deal = await process_deal(ad)
                    if deal:
                        await send_deal_to_users(deal)
                        
                # Respectful delay between searches
                await asyncio.sleep(SCRAPING_DELAY * 2)
            except Exception as e:
                logger.error(f"Error monitoring term {term}: {e}")
        
        logger.info("Deal monitoring cycle completed.")
    except Exception as e:
        logger.error(f"Error in monitor_deals: {e}")
        logger.error(traceback.format_exc())

# Bot events
@bot.event
async def on_ready():
    """
    Bot initialization
    """
    logger.info(f'{bot.user} has logged in!')
    load_data()
    monitor_deals.start()

@bot.event
async def on_command_error(ctx, error):
    """
    Handle command errors
    """
    if isinstance(error, commands.CommandNotFound):
        await ctx.send("❌ الأمر مش موجود. استخدم !olxhelp علشان تشوف الأوامر المتاحة.")
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("❌ يرجى تقديم جميع الوسائط المطلوبة للأمر. استخدم !olxhelp علشان تشوف كيفية استخدام الأمر.")
    else:
        logger.error(f"Command error: {error}")
        await ctx.send("❌ حصل خطأ. جرب تاني.")

# Additional command to set user preferences
@bot.command(name='setpref')
async def set_preference(ctx, pref_type: str, *, value: str):
    """
    Set user preferences
    Usage: !setpref interest mobile
           !setpref maxprice 15000
           !setpref location cairo
    """
    try:
        user_id = str(ctx.author.id)
        
        # Initialize user data if not exists
        if user_id not in users_data:
            users_data[user_id] = {
                'discord_id': user_id,
                'username': str(ctx.author),
                'dm_enabled': False,
                'interest': '',
                'max_price': None,
                'location': ''
            }
        
        pref_type = pref_type.lower()
        if pref_type == 'interest':
            users_data[user_id]['interest'] = value
            save_users()
            await ctx.send(f"✅ تم تعيين الاهتمام إلى: {value}")
        elif pref_type == 'maxprice':
            try:
                max_price = float(value)
                users_data[user_id]['max_price'] = max_price
                save_users()
                await ctx.send(f"✅ تم تعيين الحد الأقصى للسعر إلى: {max_price} جنيه")
            except ValueError:
                await ctx.send("❌ السعر يجب يكون رقم. مثال: !setpref maxprice 15000")
        elif pref_type == 'location':
            users_data[user_id]['location'] = value
            save_users()
            await ctx.send(f"✅ تم تعيين الموقع إلى: {value}")
        else:
            await ctx.send("❌ النوع مش صحيح. الخيارات المتاحة: interest, maxprice, location")
    except Exception as e:
        logger.error(f"Error in set_preference: {e}")
        await ctx.send("❌ حصل خطأ أثناء تعيين التفضيلات.")

# Bot commands
@bot.command(name='olxhelp')
async def help_command(ctx):
    """
    Display help information
    """
    help_text = """🤖 أوامر البوت:

!olxhelp - يعرض كل الأوامر المتاحة

!find <اسم الحاجة> - يدور على حاجة معينة في OLX
مثال: !find iphone 13

!deal <قسم> - يطلع أحدث الصفقات في قسم معين
الأقسام المتاحة: gpu, cpu, pc, لابتوب, موبايل, بلايستيشن, عربية, شقة

!dm - يفعّل إرسال التنبيهات على الخاص

!ndm - يقفل إرسال التنبيهات على الخاص

!setpref <النوع> <القيمة> - يحدد تفضيلاتك
أنواع التفضيلات:
- interest <قيمة> - يحدد اهتمامك (مثال: !setpref interest mobile)
- maxprice <قيمة> - يحدد الحد الأقصى للسعر (مثال: !setpref maxprice 15000)
- location <قيمة> - يحدد الموقع (مثال: !setpref location cairo)"""
    
    await ctx.send(help_text)

@bot.command(name='find')
async def find_command(ctx, *, query: str):
    """
    Search for specific items on OLX
    """
    try:
        await ctx.send(f"🔍 بدور على '{query}' في OLX...")
        
        # Scrape OLX for the query
        ads = await scrape_olx_search(query)
        
        if not ads:
            await ctx.send("❌ ما لقيتش حاجات مطابقة للبحث.")
            return
        
        # Process ads and filter good deals
        good_deals = []
        for ad in ads:
            deal = await process_deal(ad)
            if deal and deal.get('rating') in ['🟢', '🟡']:
                good_deals.append(deal)
        
        # Sort by deal quality (best first)
        good_deals.sort(key=lambda x: x.get('profit_percentage', 0), reverse=True)
        
        if not good_deals:
            await ctx.send("❌ ما لقيتش صفقات كويسة للموضوع ده.")
            return
        
        # Send top deals (limit to 5 to avoid spam)
        for i, deal in enumerate(good_deals[:5]):
            message = f"""⚪ صفقة #{i+1}:

الحاجة: {deal.get('title', 'N/A')}
السعر: {deal.get('price', 'N/A')} جنيه
المكان: {deal.get('location', 'N/A')}

الرابط: {deal.get('url', 'N/A')}"""
            
            await ctx.send(message)
            
    except Exception as e:
        logger.error(f"Error in find_command: {e}")
        await ctx.send("❌ حصل خطأ أثناء البحث. جرب تاني.")

@bot.command(name='deal')
async def deal_command(ctx, category: str):
    """
    Show recent deals in a specific category
    """
    try:
        valid_categories = ['gpu', 'cpu', 'pc', 'لابتوب', 'موبايل', 'بلايستيشن', 'عربية', 'شقة']
        if category.lower() not in valid_categories:
            await ctx.send(f"❌ القسم مش صحيح. الأقسام المتاحة: {', '.join(valid_categories)}")
            return
        
        # Map categories to search terms
        category_search_map = {
            'gpu': 'gpu',
            'cpu': 'cpu',
            'pc': 'desktop computer',
            'لابتوب': 'laptop',
            'موبايل': 'mobile phone',
            'بلايستيشن': 'playstation',
            'عربية': 'car',
            'شقة': 'apartment'
        }
        
        search_term = category_search_map.get(category.lower(), category.lower())
        
        await ctx.send(f"🔍 بدور على أحدث الصفقات في قسم '{category}'...")
        
        # Scrape using search instead of category URLs
        ads = await scrape_olx_search(search_term)
        
        if not ads:
            await ctx.send("❌ ما لقيتش إعلانات في القسم ده.")
            return
        
        # Process ads and filter good deals
        good_deals = []
        for ad in ads:
            deal = await process_deal(ad)
            if deal and deal.get('rating') in ['🟢', '🟡']:
                good_deals.append(deal)
        
        # Sort by newest first
        good_deals.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
        
        if not good_deals:
            await ctx.send("❌ ما لقيتش صفقات كويسة في القسم ده.")
            return
        
        # Send top deals (limit to 5 to avoid spam)
        for i, deal in enumerate(good_deals[:5]):
            message = f"""⚪ صفقة #{i+1}:

الحاجة: {deal.get('title', 'N/A')}
السعر: {deal.get('price', 'N/A')} جنيه
المكان: {deal.get('location', 'N/A')}

الرابط: {deal.get('url', 'N/A')}"""
            
            await ctx.send(message)
            
    except Exception as e:
        logger.error(f"Error in deal_command: {e}")
        await ctx.send("❌ حصل خطأ أثناء البحث. جرب تاني.")

@bot.command(name='dm')
async def dm_command(ctx):
    """
    Enable DM notifications for the user
    """
    try:
        user_id = str(ctx.author.id)
        
        # Initialize user data if not exists
        if user_id not in users_data:
            users_data[user_id] = {
                'discord_id': user_id,
                'username': str(ctx.author),
                'dm_enabled': True,
                'interest': '',
                'max_price': None,
                'location': ''
            }
        else:
            users_data[user_id]['dm_enabled'] = True
        
        save_users()
        await ctx.send("✅ تم تفعيل إرسال التنبيهات على الخاص! استخدم !setpref علشان تحدد تفضيلاتك.")
    except Exception as e:
        logger.error(f"Error in dm_command: {e}")
        await ctx.send("❌ حصل خطأ أثناء تفعيل التنبيهات.")

@bot.command(name='ndm')
async def ndm_command(ctx):
    """
    Disable DM notifications for the user
    """
    try:
        user_id = str(ctx.author.id)
        
        if user_id in users_data:
            users_data[user_id]['dm_enabled'] = False
            save_users()
            await ctx.send("✅ تم إيقاف إرسال التنبيهات على الخاص.")
        else:
            await ctx.send("❌ أنت مش مشترك في التنبيهات أصلاً.")
    except Exception as e:
        logger.error(f"Error in ndm_command: {e}")
        await ctx.send("❌ حصل خطأ أثناء إيقاف التنبيهات.")

# Run the bot
if __name__ == "__main__":
    if not DISCORD_BOT_TOKEN:
        print("Please set the DISCORD_BOT_TOKEN environment variable")
        exit(1)
    
    bot.run(DISCORD_BOT_TOKEN)