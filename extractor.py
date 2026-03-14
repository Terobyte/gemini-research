"""
Report Extractor Module
Parses Deep Research HTML output and converts to Markdown
"""

from pathlib import Path
from datetime import datetime
from typing import Optional
import re

from html2text import HTML2Text
from loguru import logger
from slugify import slugify


# Default output directory as per requirements
DEFAULT_OUTPUT_DIR = Path.home() / "Desktop" / "Personal Researchs"


class ReportExtractor:
    """Extracts and saves Deep Research reports as Markdown."""
    
    def __init__(self, output_dir: Optional[Path] = None):
        """
        Initialize extractor.
        
        Args:
            output_dir: Directory for saved reports. 
                        Defaults to ~/Desktop/Personal Researchs/
        """
        self.output_dir = Path(output_dir) if output_dir else DEFAULT_OUTPUT_DIR
        self.output_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"Report output directory: {self.output_dir}")
        
        # Configure html2text
        self.html_converter = HTML2Text()
        self.html_converter.ignore_links = False
        self.html_converter.ignore_images = False
        self.html_converter.ignore_emphasis = False
        self.html_converter.body_width = 0  # Don't wrap lines
        self.html_converter.unicode_snob = True
        self.html_converter.skip_internal_links = False
    
    def slugify(self, text: str) -> str:
        """
        Convert text to URL-safe slug for filename.
        
        Args:
            text: Input text to slugify
            
        Returns:
            Slugified string safe for filenames
        """
        return slugify(text, max_length=80)
    
    def extract(self, html: str, query: str) -> str:
        """
        Extract and convert HTML content to Markdown.
        
        Args:
            html: Raw HTML content from Deep Research
            query: Original user query for metadata
            
        Returns:
            Markdown formatted report
        """
        # Convert HTML to Markdown
        markdown_body = self.html_converter.handle(html)
        
        # Create frontmatter
        date_str = datetime.now().strftime("%Y-%m-%d")
        frontmatter = f"""---
date: {date_str}
query: "{query}"
---

"""
        
        # Add title from query
        title = f"# {query.strip()}\n\n"
        
        # Combine all parts
        full_markdown = frontmatter + title + markdown_body
        
        logger.info(f"Extracted {len(markdown_body)} characters of markdown")
        return full_markdown
    
    def generate_filename(self, query: str) -> str:
        """
        Generate filename from query.
        
        Format: YYYY-MM-DD_slugified-query.md
        
        Args:
            query: User's research query
            
        Returns:
            Filename string
        """
        date_str = datetime.now().strftime("%Y-%m-%d")
        slug = self.slugify(query)
        return f"{date_str}_{slug}.md"
    
    def save_report(self, query: str, content: str) -> Path:
        """
        Save report to file.
        
        Args:
            query: User's research query (for filename generation)
            content: Full HTML content of the report
            
        Returns:
            Path to saved file
        """
        # Extract markdown from HTML
        markdown = self.extract(content, query)
        
        # Generate filename
        filename = self.generate_filename(query)
        filepath = self.output_dir / filename
        
        # Write file
        filepath.write_text(markdown, encoding="utf-8")
        logger.success(f"Report saved to: {filepath}")
        
        return filepath
    
    def save_markdown(self, query: str, markdown: str) -> Path:
        """
        Save pre-converted markdown to file.
        
        Args:
            query: User's research query (for filename generation)
            markdown: Already converted markdown content
            
        Returns:
            Path to saved file
        """
        # Generate filename
        filename = self.generate_filename(query)
        filepath = self.output_dir / filename
        
        # Write file
        filepath.write_text(markdown, encoding="utf-8")
        logger.success(f"Report saved to: {filepath}")
        
        return filepath


def clean_html(html: str) -> str:
    """
    Clean and preprocess HTML before conversion.
    
    Args:
        html: Raw HTML string
        
    Returns:
        Cleaned HTML string
    """
    # Remove script tags
    html = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL | re.IGNORECASE)
    
    # Remove style tags
    html = re.sub(r'<style[^>]*>.*?</style>', '', html, flags=re.DOTALL | re.IGNORECASE)
    
    # Remove comments
    html = re.sub(r'<!--.*?-->', '', html, flags=re.DOTALL)
    
    # Remove excess whitespace
    html = re.sub(r'\n\s*\n', '\n\n', html)
    
    return html.strip()


def extract_text_from_element(element) -> str:
    """
    Extract text content from a DOM element.
    
    Args:
        element: Playwright element handle
        
    Returns:
        Text content of element
    """
    try:
        return element.inner_text()
    except Exception as e:
        logger.warning(f"Failed to extract text: {e}")
        return ""
