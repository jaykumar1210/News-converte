#!/usr/bin/env python3
"""
CUTA Email to News Converter
Converts email HTML to formatted news articles with metadata
"""

import re
import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin
import sys
import os
import tempfile
import shutil
from html import escape

# Cache directory for storing metadata
CACHE_DIR = os.path.join(tempfile.gettempdir(), 'cuta_email_converter_cache')

def clear_cache():
    """Clear the metadata cache"""
    if os.path.exists(CACHE_DIR):
        shutil.rmtree(CACHE_DIR)
        print(f"Cache cleared: {CACHE_DIR}", file=sys.stderr)
    else:
        print("No cache to clear", file=sys.stderr)

def get_article_metadata(url, use_cache=True):
    """Fetch Open Graph metadata from URL with caching"""
    # Create cache directory if it doesn't exist
    if use_cache:
        os.makedirs(CACHE_DIR, exist_ok=True)
        
        # Generate cache filename from URL
        import hashlib
        cache_key = hashlib.md5(url.encode()).hexdigest()
        cache_file = os.path.join(CACHE_DIR, f"{cache_key}.json")
        
        # Check if cached version exists
        if os.path.exists(cache_file):
            try:
                import json
                with open(cache_file, 'r') as f:
                    cached_data = json.load(f)
                    print(f"Using cached metadata for: {url[:60]}...", file=sys.stderr)
                    return cached_data
            except Exception:
                pass  # If cache read fails, fetch fresh
    
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9',
            'Referer': 'https://www.google.com/'
        }
        response = requests.get(url, headers=headers, timeout=15, allow_redirects=True)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, 'html.parser')
        
        # Get Open Graph image - try multiple meta tags
        image_url = None
        
        # Try og:image first
        og_image = soup.find('meta', property='og:image')
        if og_image and og_image.get('content'):
            image_url = og_image['content']
        
        # Try og:image:secure_url
        if not image_url:
            og_image_secure = soup.find('meta', property='og:image:secure_url')
            if og_image_secure and og_image_secure.get('content'):
                image_url = og_image_secure['content']
        
        # Fallback to twitter:image
        if not image_url:
            twitter_image = soup.find('meta', attrs={'name': 'twitter:image'})
            if twitter_image and twitter_image.get('content'):
                image_url = twitter_image['content']
        
        # Additional fallback for twitter:image with property attribute
        if not image_url:
            twitter_image_prop = soup.find('meta', property='twitter:image')
            if twitter_image_prop and twitter_image_prop.get('content'):
                image_url = twitter_image_prop['content']
        
        # Get Open Graph description
        og_desc = soup.find('meta', property='og:description')
        description = og_desc['content'] if og_desc and og_desc.get('content') else None
        
        # Fallback to meta description
        if not description:
            meta_desc = soup.find('meta', attrs={'name': 'description'})
            description = meta_desc['content'] if meta_desc and meta_desc.get('content') else None
        
        # Additional fallback to twitter:description
        if not description:
            twitter_desc = soup.find('meta', attrs={'name': 'twitter:description'})
            description = twitter_desc['content'] if twitter_desc and twitter_desc.get('content') else "Click to read the full article"
        
        # Get domain
        domain = urlparse(url).netloc.replace('www.', '')
        
        # Detect if it's a video link
        is_video = False
        if 'youtube.com' in url or 'youtu.be' in url or 'video' in url.lower():
            is_video = True
        elif soup.find('meta', property='og:type', content='video'):
            is_video = True
        
        metadata = {
            'image': image_url or f'https://via.placeholder.com/1600x900?text={domain}',
            'description': description[:200] if description else "Click to read the full article",
            'domain': domain,
            'is_video': is_video
        }
        
        # Cache the result
        if use_cache:
            try:
                import json
                with open(cache_file, 'w') as f:
                    json.dump(metadata, f)
            except Exception:
                pass  # If cache write fails, continue anyway
        
        return metadata
        
    except Exception as e:
        print(f"Error fetching metadata: {e}", file=sys.stderr)
        domain = urlparse(url).netloc.replace('www.', '')
        return {
            'image': f'https://via.placeholder.com/1600x900?text={domain}',
            'description': 'Click to read the full article',
            'domain': domain,
            'is_video': False
        }

def safe_http_url(value):
    if not isinstance(value, str):
        return ''
    try:
        parsed = urlparse(value)
        return value if parsed.scheme in ('http', 'https') and parsed.hostname else ''
    except ValueError:
        return ''


def create_link_preview(url, title, metadata):
    """Generate HTML for link preview card"""
    url = safe_http_url(url)
    if not url:
        return ''
    image = safe_http_url(urljoin(url, metadata.get('image') or ''))
    video_badge = '<div class="play-badge"><span><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg></span></div>' if metadata['is_video'] else ''
    
    html = f'''<div class="link-preview">
  <div class="preview-container">
    <div class="preview-image">
      <a href="{escape(url, quote=True)}" target="_blank" rel="noopener">
        <img src="{escape(image, quote=True)}" alt="{escape(title)}">{video_badge}
      </a>
    </div>
    <div class="preview-content">
      <div class="preview-title">
        <a href="{escape(url, quote=True)}" target="_blank" rel="noopener">
          {escape(title)}
        </a>
      </div>
      <div class="preview-description">{escape(metadata['description'])}</div>
      <div class="preview-url">{escape(metadata['domain'])}</div>
    </div>
  </div>
</div>
'''
    return html

def parse_email_html(html_content, use_cache=True):
    """Parse email HTML and extract links"""
    soup = BeautifulSoup(html_content, 'html.parser')
    
    output_html = ''
    current_section = None
    seen_urls = set()
    
    # Find all divs
    for div in soup.find_all('div'):
        text = div.get_text().strip()
        
        if not text:
            continue
            
        # Detect section headers
        if 'CUTA MEMBER' in text.upper() or 'MEMBRES DE L\'ACTU' in text.upper():
            output_html += '<div class="section-header">CUTA MENTIONS</div>\n\n'
            current_section = 'cuta'
            continue
            
        if 'CANADIAN POLITICS' in text.upper():
            output_html += '<div class="section-header">CANADIAN POLITICS AND OTHER HEADLINES</div>\n\n'
            current_section = 'politics'
            continue
            
        if 'MUNICIPAL AFFAIRS' in text.upper():
            output_html += '<div class="section-header">MUNICIPAL AFFAIRS AND OTHER TRANSIT NEWS</div>\n\n'
            current_section = 'municipal'
            continue
            
        if 'OPINION' in text.upper() and len(text) < 20:
            output_html += '<div class="section-header">OPINION</div>\n\n'
            current_section = 'opinion'
            continue
        
        # Extract links
        link = div.find('a', href=True)
        if link and safe_http_url(link['href']):
            url = link['href']
            if url in seen_urls:
                continue
            # Normalize whitespace - replace line breaks and multiple spaces with single space
            title = ' '.join(link.get_text().split())
            
            # Clean up title - only remove common news source patterns at the end
            # More conservative approach to avoid cutting off legitimate titles
            title = re.sub(r'\s*-\s*(CBC News|CTV News|Global News|The Globe and Mail|National Post|Toronto Star|Mass Transit Magazine|ReNew Canada|Radio Canada|CBC|CTV)$', '', title, flags=re.IGNORECASE).strip()
            
            if title and len(title) > 10:  # Avoid short/empty titles
                print(f"Fetching metadata for: {title[:60]}...", file=sys.stderr)
                seen_urls.add(url)
                metadata = get_article_metadata(url, use_cache)
                output_html += create_link_preview(url, title, metadata)
    
    return output_html

def main():
    """Main function"""
    # Check for clear cache flag
    if '--clear-cache' in sys.argv:
        clear_cache()
        return
    
    # Check for help flag
    if '--help' in sys.argv or '-h' in sys.argv:
        print("CUTA Email to News Converter", file=sys.stderr)
        print("\nUsage:", file=sys.stderr)
        print("  python email_converter.py [file.html]     - Convert email HTML", file=sys.stderr)
        print("  python email_converter.py --clear-cache   - Clear metadata cache", file=sys.stderr)
        print("  python email_converter.py --no-cache      - Disable cache for this run", file=sys.stderr)
        print("  python email_converter.py --help          - Show this help", file=sys.stderr)
        return
    
    use_cache = '--no-cache' not in sys.argv
    
    # Remove flags from argv to get file argument
    args = [arg for arg in sys.argv[1:] if not arg.startswith('--')]
    
    if len(args) > 0:
        # Read from file
        with open(args[0], 'r', encoding='utf-8') as f:
            html_content = f.read()
    else:
        # Read from stdin
        print("Paste email HTML (press Ctrl+D when done):", file=sys.stderr)
        html_content = sys.stdin.read()
    
    print("Processing email and fetching metadata...", file=sys.stderr)
    if use_cache:
        print("(Using cache - run with --clear-cache to refresh)", file=sys.stderr)
    output = parse_email_html(html_content, use_cache)
    
    print("\n" + "="*80, file=sys.stderr)
    print("FORMATTED HTML OUTPUT:", file=sys.stderr)
    print("="*80 + "\n", file=sys.stderr)
    
    print(output)
    
    print("\n" + "="*80, file=sys.stderr)
    print("Copy the HTML above and paste into WordPress (Text/HTML mode)", file=sys.stderr)
    print("="*80, file=sys.stderr)

if __name__ == '__main__':
    main()
