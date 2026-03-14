"""
StealthBrowser - Anti-detection browser using patchright.

Provides headless/headed browser sessions with Google session persistence.
"""

import json
from pathlib import Path
from typing import Optional

from loguru import logger
from patchright.sync_api import sync_playwright, Browser, BrowserContext, Page, Playwright


class StealthBrowser:
    """
    Anti-detection browser using patchright (Playwright with patches).

    Features:
    - Patches Chromium binary to hide automation markers
    - Stores Playwright storage state for session persistence
    - Metal GPU flags for macOS
    - Anti-fingerprinting measures
    """

    PROJECT_DIR = Path(__file__).parent
    SESSION_FILE = PROJECT_DIR / "session.json"
    USER_DATA_DIR = Path.home() / ".cache" / "gemini-browser"
    
    def __init__(self, headless: bool = False):
        """
        Initialize StealthBrowser.
        
        Args:
            headless: If True, run in headless mode (no visible window)
        """
        self.headless = headless
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None  # Public page attribute
        self._storage_state_path: Optional[Path] = None
        self._use_persistent: bool = False
    
    def start(self, headless: Optional[bool] = None, storage_state: Optional[Path] = None) -> Page:
        """
        Start browser and return a new page.
        
        Args:
            headless: Override headless mode (optional)
            storage_state: Path to saved session state file
            
        Returns:
            Page: Playwright Page object
        """
        # Override headless if specified
        if headless is not None:
            self.headless = headless
        
        logger.info("Starting StealthBrowser (headless={})...", self.headless)
        
        self._playwright = sync_playwright().start()
        
        # Launch browser with anti-detection
        self._browser = self._playwright.chromium.launch(
            headless=self.headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--disable-infobars",
                "--disable-dev-shm-usage",
                "--no-sandbox",
                "--disable-setuid-sandbox",
            ],
        )
        
        # Create context
        context_options = {
            "viewport": {"width": 1920, "height": 1080},
            "user_agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        }

        # Load session if requested or if the default session file exists.
        session_file = Path(storage_state) if storage_state else self.SESSION_FILE
        if session_file.exists():
            logger.info("Loading saved session from {}", session_file)
            context_options["storage_state"] = str(session_file.resolve())
            self._storage_state_path = session_file
        
        self._context = self._browser.new_context(**context_options)
        self.page = self._context.new_page()
        
        logger.info("Browser started successfully")
        return self.page
    
    def navigate(self, url: str, timeout: int = 60000) -> None:
        """
        Navigate to URL.
        
        Args:
            url: URL to navigate to
            timeout: Timeout in milliseconds (default: 60s)
        """
        if not self.page:
            raise RuntimeError("Browser not started. Call start() first.")
        
        logger.info("Navigating to: {}", url)
        self.page.goto(url, wait_until="load", timeout=timeout)
    
    def load_session(self, path: Path) -> bool:
        """
        Validate session file exists.
        
        Note: Actual session loading happens in start() via storage_state param.
        This method just validates the file exists and has correct structure.
        
        Args:
            path: Path to session file
            
        Returns:
            True if session file is valid
        """
        if not path.exists():
            logger.warning("Session file not found: {}", path)
            return False
        
        try:
            with open(path, "r") as f:
                data = json.load(f)
            
            if "cookies" not in data:
                logger.warning("Invalid session file: missing cookies")
                return False
            
            logger.info("Session file validated: {} cookies", len(data.get("cookies", [])))
            self._storage_state_path = path
            return True
            
        except json.JSONDecodeError as e:
            logger.error("Invalid session file: {}", e)
            return False
    
    def _inject_stealth_scripts(self):
        """Inject JavaScript to hide automation markers."""
        # Note: init scripts can cause DNS issues in some environments
        # Patchright already handles basic stealth, so we skip additional scripts
        pass
    
    def save_session(self, path: Optional[Path] = None) -> None:
        """
        Save current session (cookies + localStorage) to file.
        """
        if not self._context:
            raise RuntimeError("Browser context not started. Call start() first.")

        target = Path(path) if path else self.SESSION_FILE
        target.parent.mkdir(parents=True, exist_ok=True)
        self._context.storage_state(path=str(target))
        self._storage_state_path = target
        logger.info("Session saved to {}", target)
    
    def close(self, save_session: bool = False) -> None:
        """Close browser and cleanup."""
        logger.info("Closing browser...")

        if save_session and self._context:
            target = self._storage_state_path or self.SESSION_FILE
            try:
                self.save_session(target)
            except Exception as e:
                logger.warning("Failed to save session on close: {}", e)

        if self.page:
            try:
                self.page.close()
            except Exception as e:
                logger.debug("Ignoring page close error: {}", e)
        if self._context:
            try:
                self._context.close()
            except Exception as e:
                logger.debug("Ignoring context close error: {}", e)
        if self._browser:
            try:
                self._browser.close()
            except Exception as e:
                logger.debug("Ignoring browser close error: {}", e)
        if self._playwright:
            try:
                self._playwright.stop()
            except Exception as e:
                logger.debug("Ignoring playwright stop error: {}", e)
        
        self.page = None
        self._context = None
        self._browser = None
        self._playwright = None

        logger.info("Browser closed")
    
    def __enter__(self) -> "StealthBrowser":
        """Context manager entry."""
        self.start()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()
