
def import_cookies_from_json(channel_id: str, cookies_json_str: str) -> bool:
    import json
    from playwright.sync_api import sync_playwright
    from pathlib import Path
    import sys
    import asyncio
    
    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
        
    try:
        cookies = json.loads(cookies_json_str)
        if isinstance(cookies, dict) and 'cookies' in cookies:
            cookies = cookies['cookies']
            
        profile_path = Path('browser_profiles') / channel_id
        profile_path.mkdir(parents=True, exist_ok=True)
        
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                user_data_dir=str(profile_path),
                headless=True,
                args=['--disable-blink-features=AutomationControlled']
            )
            context.add_cookies(cookies)
            context.close()
        return True
    except Exception as e:
        print(f'Error importing cookies: {e}')
        return False
