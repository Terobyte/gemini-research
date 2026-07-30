#!/usr/bin/env python3
"""
Google Gemini Deep Research Automation Script

Usage:
    python deep_research.py --login     # First time - save session
    python deep_research.py "query"     # Run research
"""

from __future__ import annotations

import sys
import time
import re
from pathlib import Path
from typing import Optional

import click
from loguru import logger

from browser import StealthBrowser
from extractor import ReportExtractor

# Configure logger
logger.remove()
logger.add(
    sys.stderr,
    format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{message}</cyan>",
    level="DEBUG",
)

# Paths
PROJECT_DIR = Path(__file__).parent
SESSION_FILE = PROJECT_DIR / "session.json"
OUTPUT_DIR = Path.home() / "Desktop" / "Personal Researchs"
DEBUG_DIR = PROJECT_DIR / "debug"


class DeepResearchAutomator:
    """Automates Google Gemini Deep Research."""

    def __init__(self):
        self.browser = StealthBrowser()
        self.extractor = ReportExtractor()
        self.last_error: Optional[str] = None
        self.last_chat_url: Optional[str] = None

    def login(self) -> None:
        """Login flow - open browser, wait for manual login, save session."""
        logger.info("Starting login flow...")

        self.browser.start(headless=False)
        self.browser.navigate("https://gemini.google.com")

        logger.info("Please log in to your Google account in the browser window.")
        logger.info("Press Enter here when you have successfully logged in...")
        input()

        self.browser.save_session(SESSION_FILE)
        logger.success(f"Session saved to {SESSION_FILE}")

        # Don't close browser - keep it for next run
        logger.info("Browser will stay open. Run your research query now.")
        # self.browser.close()  # Keep browser open

    def _refresh_session_interactively(self) -> bool:
        """Re-open Gemini in a visible browser so the user can refresh an expired session."""
        logger.warning("Saved session is no longer valid. Switching to visible browser for re-login...")

        self.browser.close()
        self.browser = StealthBrowser()
        self.browser.start(headless=False)
        self.browser.navigate("https://gemini.google.com")

        logger.info("Please log in to your Google account in the browser window.")
        logger.info("Press Enter here after you have successfully logged in...")
        input()

        self.browser.save_session(SESSION_FILE)
        logger.success(f"Session refreshed and saved to {SESSION_FILE}")

        self.browser.navigate("https://gemini.google.com/app")
        time.sleep(3)
        return not self._needs_login()

    def run_research(self, query: str, timeout: int = 1800) -> Optional[Path]:
        """
        Run a Deep Research query.
        
        Args:
            query: The research query
            
        Returns:
            Path to saved report file, or None on failure
        """
        logger.info(f"Starting Deep Research for: {query}")
        self.last_error = None
        self.last_chat_url = None

        self.browser.start(headless=True, storage_state=SESSION_FILE)

        try:
            # Navigate to Gemini app
            logger.info("Navigating to Gemini...")
            self.browser.navigate("https://gemini.google.com/app")
            time.sleep(3)

            # Check if we need to login
            if self._needs_login():
                if not self._refresh_session_interactively():
                    logger.error("Login refresh failed or session is still invalid")
                    return None

            self._open_new_chat()

            # Select Deep Research tool
            logger.info("Selecting Deep Research tool...")
            if not self._select_deep_research():
                logger.error("Failed to select Deep Research tool")
                return None

            # Enter query
            logger.info("Entering query...")
            if not self._enter_query(query):
                logger.error("Failed to enter query")
                return None

            # Wait for and click "Start research" button
            logger.info("Waiting for research plan...")

            if not self._click_start_research():
                logger.error("Failed to start research")
                return None

            self._remember_current_chat_url()
            if self.last_chat_url:
                logger.info("Current Gemini chat: {}", self.last_chat_url)

            # Wait for research to complete
            logger.info("Research started. Waiting for completion...")
            report_html = self._wait_for_completion(timeout=timeout)

            if not report_html:
                logger.error("Research did not complete successfully")
                return None

            # Extract and save report
            logger.info("Extracting report...")
            saved_path = self.extractor.save_report(query, report_html)
            logger.success(f"Report saved to: {saved_path}")

            return saved_path

        except Exception as e:
            logger.exception(f"Error during research: {e}")
            return None
        finally:
            self.browser.close()

    def recover_report(self, chat_url: str, query: str, timeout: int = 600) -> Optional[Path]:
        """
        Recover and save a report from an existing Gemini Deep Research chat.

        Args:
            chat_url: Direct Gemini chat URL
            query: Original user query for metadata/filename

        Returns:
            Path to saved report file, or None on failure
        """
        logger.info(f"Recovering Deep Research report from: {chat_url}")
        self.last_error = None
        self.last_chat_url = chat_url

        self.browser.start(headless=True, storage_state=SESSION_FILE)

        try:
            logger.info("Navigating to existing Gemini chat...")
            self.browser.navigate(chat_url)
            time.sleep(3)

            if self._needs_login():
                if not self._refresh_session_interactively():
                    logger.error("Login refresh failed or session is still invalid")
                    return None

                self.browser.navigate(chat_url)
                time.sleep(3)

            report_html = self._wait_for_completion(timeout=timeout)

            if not report_html:
                logger.error("Could not recover a final report from the existing chat")
                return None

            logger.info("Extracting recovered report...")
            saved_path = self.extractor.save_report(query, report_html)
            logger.success(f"Recovered report saved to: {saved_path}")
            return saved_path

        except Exception as e:
            logger.exception(f"Error during report recovery: {e}")
            return None
        finally:
            self.browser.close()

    def _needs_login(self) -> bool:
        """Detect whether Gemini redirected us to an authentication flow."""
        page = self.browser.page

        if not page:
            return True

        if "accounts.google.com" in page.url:
            return True

        logged_out_selectors = [
            'text=Sign in',
            'text=Войти',
            'input[type="email"]',
            'input[type="password"]',
        ]

        for selector in logged_out_selectors:
            try:
                if page.locator(selector).count() > 0:
                    return True
            except Exception:
                continue

        return False

    def _open_new_chat(self) -> None:
        """Start from a fresh chat so UI state is predictable."""
        page = self.browser.page

        if not page:
            return

        new_chat_selectors = [
            'a:has-text("New chat")',
            'button:has-text("New chat")',
            'a:has-text("Новый чат")',
            'button:has-text("Новый чат")',
        ]

        for selector in new_chat_selectors:
            try:
                locator = page.locator(selector)
                if locator.count() > 0:
                    locator.first.click()
                    time.sleep(2)
                    logger.info("Started a new chat")
                    return
            except Exception:
                continue

    def _select_deep_research(self) -> bool:
        """Select Deep Research from the tools drawer."""
        page = self.browser.page

        try:
            already_selected = [
                'button[aria-label*="Cancel selection: Deep Research"]',
                'button[aria-label*="Отменить выбор: Deep Research"]',
            ]

            for selector in already_selected:
                try:
                    if page.locator(selector).count() > 0:
                        logger.info("Deep Research is already selected")
                        return True
                except Exception:
                    continue

            tool_menu_selectors = [
                'button:has-text("Tools")',
                'button:has-text("Инструменты")',
                'button[aria-label*="Tools"]',
                'button[aria-label*="Инструменты"]',
            ]

            for selector in tool_menu_selectors:
                try:
                    locator = page.locator(selector)
                    if locator.count() > 0:
                        locator.first.click()
                        time.sleep(1)
                        break
                except Exception:
                    continue
            else:
                logger.warning("Could not find tools menu")
                return False

            deep_research_selectors = [
                '.cdk-overlay-container button:has-text("Deep Research")',
                'button.toolbox-drawer-item-list-button:has-text("Deep Research")',
                '.toolbox-drawer-menu-item:has-text("Deep Research") button',
                '.toolbox-drawer-menu-item button:has-text("Deep Research")',
            ]

            for selector in deep_research_selectors:
                try:
                    locator = page.locator(selector)
                    if locator.count() > 0:
                        locator.first.click()
                        time.sleep(1)
                        for selected in already_selected:
                            try:
                                if page.locator(selected).count() > 0:
                                    logger.info("Selected Deep Research tool")
                                    return True
                            except Exception:
                                continue
                except Exception:
                    continue

            logger.error("Could not find Deep Research option")
            return False

        except Exception as e:
            logger.error(f"Error selecting Deep Research: {e}")
            return False

    def _enter_query(self, query: str) -> bool:
        """Enter the research query into the visible Gemini editor and submit it."""
        page = self.browser.page

        try:
            editor_selectors = [
                'rich-textarea [contenteditable="true"]:visible',
                'textarea:visible',
                '[contenteditable="true"]:visible',
            ]

            editor = None
            for selector in editor_selectors:
                try:
                    locator = page.locator(selector)
                    if locator.count() > 0:
                        editor = locator.first
                        break
                except Exception:
                    continue

            if editor is None:
                logger.error("Could not find visible input editor")
                return False

            editor.click()
            time.sleep(0.5)
            editor.fill(query)
            time.sleep(0.5)

            send_selectors = [
                'button[aria-label*="Send message"]',
                'button[aria-label*="Отправить сообщение"]',
                'button.send-button',
                'button.submit',
            ]

            for selector in send_selectors:
                try:
                    locator = page.locator(selector)
                    if locator.count() > 0:
                        locator.first.click()
                        time.sleep(0.5)
                        logger.info("Query entered and submitted")
                        return True
                except Exception:
                    continue

            editor.press("Enter")
            logger.info("Query entered and submitted with Enter")
            return True

        except Exception as e:
            logger.error(f"Error entering query: {e}")
            return False

    def _click_start_research(self) -> bool:
        """Click the 'Start research' confirmation button."""
        page = self.browser.page

        try:
            start_selectors = [
                'deep-research-confirmation-widget button.confirm-button:visible',
                'button.confirm-button:visible',
                'button[aria-label="Start research"]:visible',
                'button:has-text("Start research"):visible',
                'button:has-text("Start Research"):visible',
                'button[aria-label*="Начать исследование"]:visible',
                'button:has-text("Начать исследование"):visible',
            ]

            # Research plan generation can take a while, so keep polling.
            for attempt in range(60):
                blocking_reason = self._detect_blocking_state()
                if blocking_reason:
                    self.last_error = blocking_reason
                    logger.error(blocking_reason)
                    self._save_debug_snapshot(
                        label="blocked-before-start",
                        elapsed=attempt * 3,
                        spinner_selector=None,
                        start_research_visible=False,
                        create_report_visible=False,
                        export_visible=False,
                    )
                    return False

                for selector in start_selectors:
                    try:
                        locator = page.locator(selector)
                        if locator.count() > 0:
                            locator.last.click()
                            logger.info("Clicked 'Start research' button")
                            return True
                    except Exception:
                        continue

                if attempt in {0, 5, 10, 20, 40}:
                    logger.info("Still waiting for research plan...")

                time.sleep(3)

            logger.warning("Could not find 'Start research' button after waiting for the plan")
            return False

        except Exception as e:
            logger.error(f"Error clicking start research: {e}")
            return False

    def _wait_for_completion(self, timeout: int = 1800, poll_interval: int = 10) -> Optional[str]:
        """
        Wait for research to complete.
        
        Args:
            timeout: Maximum wait time in seconds (default 30 min)
            poll_interval: How often to check status in seconds
            
        Returns:
            HTML content of the report, or None on failure
        """
        page = self.browser.page
        start_time = time.time()
        
        logger.info(f"Waiting for research to complete (timeout: {timeout}s)...")

        start_research_selectors = [
            'deep-research-confirmation-widget button.confirm-button:visible',
            'button.confirm-button:visible',
            'button[aria-label="Start research"]:visible',
            'button:has-text("Start research"):visible',
            'button:has-text("Start Research"):visible',
            'button[aria-label*="Начать исследование"]:visible',
            'button:has-text("Начать исследование"):visible',
        ]

        create_report_selectors = [
            'button:has-text("Create report"):visible',
            'button:has-text("Create Report"):visible',
            'button:has-text("Generate report"):visible',
            'button:has-text("Generate Report"):visible',
            'button:has-text("Final report"):visible',
            'button:has-text("Generate final report"):visible',
            'button:has-text("Создать отчет"):visible',
            'button:has-text("Создать отчёт"):visible',
            'button:has-text("Сформировать отчет"):visible',
            'button:has-text("Сформировать отчёт"):visible',
            '[aria-label*="Create report"]:visible',
            '[aria-label*="Generate report"]:visible',
            '[aria-label*="Создать отчет"]:visible',
            '[aria-label*="Создать отчёт"]:visible',
        ]

        export_selectors = [
            'button[aria-label*="Export"]:visible',
            'button[aria-label*="export"]:visible',
            'button:has-text("Export"):visible',
            'button:has-text("Share"):visible',
            'button[aria-label*="Поделиться"]:visible',
            'button:has-text("Поделиться"):visible',
            '[data-test-id="export-button"]:visible',
        ]

        spinner_selectors = [
            'thinking-panel-skeleton-loader:visible',
            '.skeleton-loader-container:visible',
            'text=/Researching websites\\.\\.\\.|Выполняется поиск/i',
            'text=/Researching the web\\.\\.\\.|Выполняется поиск по/i',
        ]
        
        last_status = ""
        last_spinner_selector = None
        elapsed = 0
        research_spinner_seen = False
        research_phase_complete = False
        report_requested = False
        report_spinner_seen = False
        report_phase_complete = False
        debug_snapshot_taken = False
        last_processing_status = ""
        last_processing_status_elapsed = 0
        last_chat_refresh_elapsed = 0
        chat_refresh_interval = max(120, poll_interval * 12)
        
        while elapsed < timeout:
            elapsed = int(time.time() - start_time)
            self._remember_current_chat_url()

            blocking_reason = self._detect_blocking_state()
            if blocking_reason:
                self.last_error = blocking_reason
                self._save_debug_snapshot(
                    label="blocked",
                    elapsed=elapsed,
                    spinner_selector=last_spinner_selector,
                    start_research_visible=start_research_visible if "start_research_visible" in locals() else False,
                    create_report_visible=False,
                    export_visible=False,
                )
                logger.error(blocking_reason)
                return None

            spinner_selector = self._first_visible_selector(spinner_selectors)
            spinner_visible = spinner_selector is not None
            start_research_visible = self._has_visible_selector(start_research_selectors)
            create_report_visible = self._has_visible_selector(create_report_selectors)
            export_visible = self._has_visible_report_export(export_selectors)
            processing_status = self._get_processing_status_text()

            if spinner_selector != last_spinner_selector:
                logger.info("Spinner selector match: {}", spinner_selector or "none")
                last_spinner_selector = spinner_selector

            if processing_status and processing_status != last_processing_status:
                logger.info("Gemini research status: {}", processing_status)
                last_processing_status = processing_status
                last_processing_status_elapsed = elapsed

            if not report_requested:
                if spinner_visible:
                    if not research_spinner_seen:
                        logger.info("Research spinner appeared")
                    research_spinner_seen = True
                elif research_spinner_seen and not research_phase_complete:
                    research_phase_complete = True
                    logger.info("Research spinner disappeared; collection phase completed")

                if create_report_visible and not research_phase_complete:
                    research_phase_complete = True
                    logger.info("Create report became available; treating research phase as complete")

            if create_report_visible and research_phase_complete and not report_requested:
                if self._click_first_visible(create_report_selectors):
                    report_requested = True
                    logger.info("Clicked 'Create report' button")
                    time.sleep(5)
                    continue

            if report_requested:
                if spinner_visible:
                    if not report_spinner_seen:
                        logger.info("Report generation spinner appeared")
                    report_spinner_seen = True
                elif report_spinner_seen and not report_phase_complete:
                    report_phase_complete = True
                    logger.info("Report generation spinner disappeared")

            phase = "planning"
            if research_spinner_seen and not research_phase_complete:
                phase = "researching"
            elif research_phase_complete and not report_requested:
                phase = "ready_to_report"
            elif report_requested and not report_phase_complete:
                phase = "reporting"
            elif report_phase_complete:
                phase = "finalizing"

            if (
                not debug_snapshot_taken
                and elapsed >= 180
                and phase in {"researching", "reporting"}
            ):
                self._save_debug_snapshot(
                    label=phase,
                    elapsed=elapsed,
                    spinner_selector=spinner_selector,
                    start_research_visible=start_research_visible,
                    create_report_visible=create_report_visible,
                    export_visible=export_visible,
                )
                debug_snapshot_taken = True

            status_stale_for = (
                elapsed - last_processing_status_elapsed
                if last_processing_status
                else elapsed
            )

            if (
                self.last_chat_url
                and phase in {"researching", "reporting"}
                and elapsed - last_chat_refresh_elapsed >= chat_refresh_interval
                and status_stale_for >= chat_refresh_interval
            ):
                logger.info(
                    "Gemini chat looks stale in this browser; reloading {} to pick up server-side progress",
                    self.last_chat_url,
                )
                if self._refresh_current_chat_view():
                    last_chat_refresh_elapsed = elapsed
                    report_html = self._extract_report_html(require_final_report=True)
                    if report_html:
                        logger.success("Recovered final report after refreshing the Gemini chat.")
                        return report_html
                    continue

            report_html = None
            can_extract_final = False

            if report_requested:
                can_extract_final = report_phase_complete or (
                    report_spinner_seen and not spinner_visible
                )
            elif research_phase_complete:
                can_extract_final = not spinner_visible

            # Gemini exposes export controls before the final report is actually rendered.
            # Never extract while the spinner is still active; wait for the in-progress UI to clear.
            if can_extract_final and not spinner_visible:
                report_html = self._extract_report_html(require_final_report=True)

            if report_html:
                logger.success("Research completed! Final report extracted.")
                return report_html

            status = (
                f"Deep Research in progress... ({elapsed}s elapsed, "
                f"phase={phase}, spinner={'visible' if spinner_visible else 'hidden'}, "
                f"spinner_selector={spinner_selector or 'none'}, "
                f"create_report={'visible' if create_report_visible else 'hidden'}, "
                f"export={'visible' if export_visible else 'hidden'})"
            )
            if status != last_status:
                logger.info(status)
                last_status = status
            
            # Wait before next poll
            time.sleep(poll_interval)
        
        self._save_debug_snapshot(
            label="timeout",
            elapsed=elapsed,
            spinner_selector=last_spinner_selector,
            start_research_visible=self._has_visible_selector(start_research_selectors),
            create_report_visible=self._has_visible_selector(create_report_selectors),
            export_visible=self._has_visible_report_export(export_selectors),
        )

        logger.info("Timeout reached; attempting one final extraction from the current chat")
        report_html = self._extract_report_html(require_final_report=True)
        if report_html:
            logger.success("Recovered final report at timeout boundary.")
            return report_html

        if self.last_chat_url:
            logger.info("Final recovery attempt: reload the completed Gemini chat and extract again")
            if self._refresh_current_chat_view():
                report_html = self._extract_report_html(require_final_report=True)
                if report_html:
                    logger.success("Recovered final report after reloading the Gemini chat at timeout.")
                    return report_html

        logger.error(f"Research timed out after {timeout} seconds")
        if self.last_chat_url:
            self.last_error = (
                f"Research timed out after {timeout} seconds. "
                f"Retry with --chat-url \"{self.last_chat_url}\" to recover the report."
            )
        else:
            self.last_error = f"Research timed out after {timeout} seconds"
        return None

    def _detect_blocking_state(self) -> Optional[str]:
        """Detect visible Gemini states that block research, like exhausted quotas."""
        page = self.browser.page

        if not page:
            return None

        try:
            text = page.evaluate(
                """() => {
                    const bodyText = document.body ? (document.body.innerText || "") : "";
                    return bodyText.trim();
                }"""
            )
        except Exception as e:
            logger.debug("Could not read page text for blocking-state detection: {}", e)
            return None

        normalized = re.sub(r"\s+", " ", (text or "")).strip().lower()
        if not normalized:
            return None

        quota_markers = [
            "you've reached your limit",
            "you have reached your limit",
            "you've hit your limit",
            "you have hit your limit",
            "limit reached",
            "usage limit",
            "rate limit",
            "too many requests",
            "try again later",
            "deep research is unavailable",
            "deep research isn’t available",
            "deep research is not available",
            "upgrade to google ai",
            "upgrade to google one ai premium",
            "вы достигли лимита",
            "вы исчерпали лимит",
            "достигнут лимит",
            "лимит запросов",
            "лимит использования",
            "слишком много запросов",
            "попробуйте позже",
            "deep research недоступ",
        ]

        if any(marker in normalized for marker in quota_markers):
            preview = normalized[:220]
            return f"Gemini blocked the research request, likely due to quota or rate limits. Page text: {preview}"

        return None

    def _remember_current_chat_url(self) -> Optional[str]:
        """Persist the current chat URL so a finished report can be recovered later."""
        page = self.browser.page

        if not page:
            return self.last_chat_url

        current_url = (page.url or "").split("?", 1)[0]
        if re.match(r"^https://gemini\.google\.com/app/[A-Za-z0-9_-]+$", current_url):
            self.last_chat_url = current_url

        return self.last_chat_url

    def _refresh_current_chat_view(self) -> bool:
        """Reload the current chat so Gemini serves the latest server-side research state."""
        page = self.browser.page
        chat_url = self._remember_current_chat_url()

        if not page or not chat_url:
            return False

        try:
            page.goto(chat_url, wait_until="load", timeout=60000)
            time.sleep(5)
            self._remember_current_chat_url()
            return True
        except Exception as e:
            logger.warning("Failed to refresh Gemini chat {}: {}", chat_url, e)
            return False

    def _get_processing_status_text(self) -> str:
        """Read the visible Deep Research progress text from the page, if present."""
        page = self.browser.page

        if not page:
            return ""

        try:
            status_text = page.evaluate(
                """() => {
                    const selectors = [
                      'deep-research-processing-status .status-text',
                      '.processing-status .status-text',
                      'thinking-panel .browse-header',
                    ];

                    const chunks = [];
                    const seen = new Set();

                    for (const selector of selectors) {
                      for (const element of document.querySelectorAll(selector)) {
                        const rect = element.getBoundingClientRect();
                        const style = window.getComputedStyle(element);
                        const visible = (
                          rect.width > 0 &&
                          rect.height > 0 &&
                          style.visibility !== 'hidden' &&
                          style.display !== 'none'
                        );
                        if (!visible) continue;

                        const text = (element.innerText || '').trim();
                        if (text && !seen.has(text)) {
                          seen.add(text);
                          chunks.push(text);
                        }
                      }
                    }

                    return chunks.join(' | ');
                }"""
            )
        except Exception as e:
            logger.debug("Could not read research status text: {}", e)
            return ""

        return re.sub(r"\s+", " ", (status_text or "")).strip()

    def _has_visible_report_export(self, selectors: list[str]) -> bool:
        """Detect report export/share controls while ignoring the generic share-chat button."""
        page = self.browser.page

        if not page:
            return False

        for selector in selectors:
            try:
                locator = page.locator(selector)
                count = min(locator.count(), 10)
                for index in range(count):
                    candidate = locator.nth(index)
                    try:
                        if not candidate.is_visible():
                            continue

                        aria_label = (candidate.get_attribute("aria-label") or "").strip().lower()
                        text = (candidate.inner_text() or "").strip().lower()
                        combined = f"{aria_label} {text}".strip()

                        if "поделиться чатом" in combined or "share chat" in combined:
                            continue

                        return True
                    except Exception:
                        continue
            except Exception:
                continue

        return False

    def _has_visible_selector(self, selectors: list[str]) -> bool:
        """Return True if any selector currently matches a visible element."""
        return self._first_visible_selector(selectors) is not None

    def _first_visible_selector(self, selectors: list[str]) -> Optional[str]:
        """Return the first selector that currently matches a visible element."""
        page = self.browser.page

        for selector in selectors:
            try:
                locator = page.locator(selector)
                count = min(locator.count(), 10)
                for index in range(count):
                    try:
                        if locator.nth(index).is_visible():
                            return selector
                    except Exception:
                        continue
            except Exception:
                continue

        return None

    def _click_first_visible(self, selectors: list[str]) -> bool:
        """Click the first visible matching element from the provided selectors."""
        page = self.browser.page

        for selector in selectors:
            try:
                locator = page.locator(selector)
                count = min(locator.count(), 10)
                for index in range(count):
                    candidate = locator.nth(index)
                    try:
                        if not candidate.is_visible():
                            continue
                        candidate.click(timeout=5000)
                        return True
                    except Exception:
                        try:
                            candidate.evaluate("(node) => node.click()")
                            return True
                        except Exception:
                            continue
            except Exception:
                continue

        return False

    def _looks_like_research_plan(self, html: str) -> bool:
        """Detect the planning/pre-report state so we don't save it as the final output."""
        text = re.sub(r"<[^>]+>", " ", html)
        text = re.sub(r"\s+", " ", text).strip().lower()

        if not text:
            return True

        plan_markers = [
            "вот план",
            "here is the plan",
            "изменить план",
            "edit plan",
            "начать исследование",
            "start research",
            "результат будет готов через несколько минут",
            "result will be ready in a few minutes",
            "исследовать сайты",
            "analyze results",
            "анализировать результаты",
            "создать отчет",
            "create report",
            "без инструмента \"deep research\"",
            "without the \"deep research\" tool",
            "начинается поиск",
            "starting research",
            "starting to research",
            "researching websites",
            "research in progress",
            "идет исследование",
            "идёт исследование",
            "выполняется поиск",
        ]

        return any(marker in text for marker in plan_markers)

    def _looks_like_final_report(self, html: str) -> bool:
        """Heuristic guard to avoid saving the plan/transition screens as a report."""
        if not html or len(html) < 500:
            return False

        if self._looks_like_research_plan(html):
            return False

        text = re.sub(r"<[^>]+>", " ", html)
        text = re.sub(r"\s+", " ", text).strip()
        lowered_text = text.lower()
        heading_count = html.count("<h2") + html.count("<h3") + html.count("<h4")
        link_count = html.count("href=")
        html_length = len(html)
        text_length = len(text)

        in_progress_markers = [
            "начинается поиск",
            "starting research",
            "starting to research",
            "researching websites",
            "researching the web",
            "research in progress",
            "идет исследование",
            "идёт исследование",
            "выполняется поиск",
            "analyzing results",
            "анализировать результаты",
            "анализ результатов",
        ]

        if any(marker in lowered_text for marker in in_progress_markers):
            return False

        if html_length >= 5000:
            return heading_count >= 3 and link_count >= 5

        return text_length >= 3000 and heading_count >= 3 and link_count >= 5

    def _collect_report_candidates(self) -> list[dict]:
        """Collect large DOM fragments that look like the final report."""
        page = self.browser.page

        selectors = [
            'message-content .markdown',
            '.markdown.markdown-main-panel',
            'model-response .markdown',
            'response-element .markdown',
            '[id^="model-response"] .markdown',
            '.response-container .markdown',
            '[class*="model-response"]',
            'message-content',
            'response-content',
            '.markdown-content',
            'main',
            'article',
            '[role="main"]',
            '.conversation-container',
            '.chat-turn-container',
        ]

        try:
            candidates = page.evaluate(
                """
                (selectors) => {
                  const collected = new Map();

                  const pushCandidate = (element, source) => {
                    if (!element) return;

                    const html = (element.innerHTML || "").trim();
                    const text = (element.innerText || "").trim();
                    if (!html || text.length < 200) return;

                    const headings = element.querySelectorAll("h1, h2, h3, h4").length;
                    const links = element.querySelectorAll("a[href]").length;
                    const lists = element.querySelectorAll("ul, ol").length;
                    const paragraphs = element.querySelectorAll("p").length;
                    const structuralBonus = element.matches("main, article, [role='main']")
                      ? 600
                      : 0;
                    const score =
                      text.length +
                      headings * 250 +
                      links * 80 +
                      lists * 40 +
                      paragraphs * 20 +
                      structuralBonus;

                    const key = `${source}:${text.slice(0, 160)}`;
                    const existing = collected.get(key);
                    if (!existing || score > existing.score) {
                      collected.set(key, {
                        source,
                        html,
                        textLength: text.length,
                        htmlLength: html.length,
                        headingCount: headings,
                        linkCount: links,
                        score,
                      });
                    }
                  };

                  selectors.forEach((selector) => {
                    document.querySelectorAll(selector).forEach((element) => {
                      pushCandidate(element, selector);
                    });
                  });

                  document.querySelectorAll("main, article, [role='main'], section, div").forEach((element) => {
                    const text = (element.innerText || "").trim();
                    if (text.length < 1500) return;

                    const headings = element.querySelectorAll("h1, h2, h3, h4").length;
                    const links = element.querySelectorAll("a[href]").length;
                    if (headings < 2 || links < 3) return;

                    pushCandidate(element, "broad-dom-scan");
                  });

                  return Array.from(collected.values())
                    .sort((a, b) => b.score - a.score)
                    .slice(0, 12);
                }
                """,
                selectors,
            )
        except Exception as e:
            logger.warning("Failed to collect report candidates from DOM: {}", e)
            return []

        if candidates:
            logger.info(
                "Collected {} report candidate(s); best source={} html_length={}",
                len(candidates),
                candidates[0].get("source", "unknown"),
                candidates[0].get("htmlLength", 0),
            )

        return candidates

    def _save_debug_snapshot(
        self,
        label: str,
        elapsed: int,
        spinner_selector: Optional[str],
        start_research_visible: bool,
        create_report_visible: bool,
        export_visible: bool,
    ) -> None:
        """Persist a screenshot + HTML when the flow appears stuck."""
        page = self.browser.page

        try:
            DEBUG_DIR.mkdir(parents=True, exist_ok=True)
            stem = f"{int(time.time())}_{label}_{elapsed}s"

            screenshot_path = DEBUG_DIR / f"{stem}.png"
            html_path = DEBUG_DIR / f"{stem}.html"
            meta_path = DEBUG_DIR / f"{stem}.txt"

            page.screenshot(path=str(screenshot_path), full_page=True)
            html = page.content()
            html_path.write_text(html, encoding="utf-8")

            meta = (
                f"url: {page.url}\n"
                f"elapsed: {elapsed}\n"
                f"phase: {label}\n"
                f"spinner_selector: {spinner_selector or 'none'}\n"
                f"start_research_visible: {start_research_visible}\n"
                f"create_report_visible: {create_report_visible}\n"
                f"export_visible: {export_visible}\n"
            )
            meta_path.write_text(meta, encoding="utf-8")
            logger.info("Saved debug snapshot: {}", screenshot_path)
        except Exception as e:
            logger.warning("Failed to save debug snapshot: {}", e)

    def _extract_report_html(self, require_final_report: bool = False) -> Optional[str]:
        """Extract the HTML content of the research report."""
        page = self.browser.page

        try:
            best_candidate = None

            for candidate in self._collect_report_candidates():
                html = candidate.get("html", "")
                if not html or len(html) <= 100:
                    continue

                if self._looks_like_final_report(html):
                    logger.info(
                        "Extracted {} characters of final report HTML from {}",
                        len(html),
                        candidate.get("source", "unknown"),
                    )
                    return html

                if not self._looks_like_research_plan(html):
                    if best_candidate is None or len(html) > len(best_candidate):
                        best_candidate = html

            page_html = page.content()
            if self._looks_like_final_report(page_html):
                logger.info(f"Extracted {len(page_html)} characters from full page content")
                return page_html

            if best_candidate and not require_final_report:
                logger.info(f"Returning best non-final candidate with {len(best_candidate)} characters")
                return best_candidate

            logger.warning("Could not find a final report container yet")
            return None
            
        except Exception as e:
            logger.error(f"Error extracting report HTML: {e}")
            return None


# CLI Interface
@click.command()
@click.option("--login", "do_login", is_flag=True, help="Login and save session")
@click.option("--chat-url", help="Recover and save a report from an existing Gemini chat URL")
@click.option("--timeout", default=1800, show_default=True, type=int, help="Maximum wait time in seconds")
@click.argument("query", required=False)
def main(do_login: bool, chat_url: Optional[str], timeout: int, query: Optional[str]):
    """
    Google Gemini Deep Research Automation
    
    Run with --login first to save your Google session.
    Then run with a query to execute Deep Research.
    """
    automator = DeepResearchAutomator()
    
    if do_login:
        automator.login()
        return

    if chat_url:
        if not query:
            click.echo("Error: Please provide the original query when using --chat-url")
            click.echo('Usage: python deep_research.py --chat-url "https://gemini.google.com/app/..." "your research query"')
            sys.exit(1)

        result = automator.recover_report(chat_url, query, timeout=timeout)
        if result:
            click.echo(f"\n✅ Report recovered! Saved to: {result}")
        else:
            if automator.last_error:
                click.echo(f"\n❌ Report recovery failed: {automator.last_error}")
            else:
                click.echo("\n❌ Report recovery failed. Check logs for details.")
            sys.exit(1)
        return
    
    if not query:
        click.echo("Error: Please provide a query or use --login")
        click.echo("Usage: python deep_research.py \"your research query\"")
        sys.exit(1)
    
    result = automator.run_research(query, timeout=timeout)
    
    if result:
        click.echo(f"\n✅ Research complete! Report saved to: {result}")
    else:
        if automator.last_error:
            click.echo(f"\n❌ Research failed: {automator.last_error}")
        else:
            click.echo("\n❌ Research failed. Check logs for details.")
        sys.exit(1)


if __name__ == "__main__":
    main()
