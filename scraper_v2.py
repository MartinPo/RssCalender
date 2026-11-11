#!/usr/bin/env python3
import re
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import hashlib
from bs4 import BeautifulSoup
import requests

# Configuration
TODAY = datetime(2026, 11, 11)
CUTOFF_DATE = TODAY + timedelta(days=60)  # Next 2 months
EXCLUDE_KEYWORDS = ['Betei', 'Sport', 'Garten', 'ausverkauft']
TARGET_CITIES = ['Ulm', 'Neu-Ulm', 'Neu Ulm']

class Event:
    def __init__(self, title: str, start: datetime, end: Optional[datetime],
                 location: str, description: str, url: str, categories: List[str]):
        self.title = title.strip()
        self.start = start
        self.end = end or start + timedelta(hours=2)
        self.location = location.strip()
        self.description = description[:200].strip()
        self.url = url
        self.categories = categories
        self.uid = self._generate_uid()

    def _generate_uid(self) -> str:
        """Generate a unique ID based on event data"""
        base = f"{self.title}-{self.start.strftime('%Y-%m-%d')}-{self.location}".lower()
        base = re.sub(r'[^a-z0-9-]', '', base.replace(' ', '-'))
        base = re.sub(r'-+', '-', base)
        return f"ulm-event-{base[:80]}"

    def to_ics(self) -> str:
        """Convert event to ICS format"""
        dtstamp = datetime.now().strftime('%Y%m%dT%H%M%SZ')
        dtstart = self.start.strftime('%Y%m%dT%H%M%S')
        dtend = self.end.strftime('%Y%m%dT%H%M%S')

        # Escape special characters for ICS
        summary = self.title.replace('\\', '\\\\').replace(',', '\\,').replace(';', '\\;')
        description = self.description.replace('\\', '\\\\').replace(',', '\\,').replace('\n', '\\n')
        location = self.location.replace('\\', '\\\\').replace(',', '\\,')

        categories = ','.join(self.categories) if self.categories else 'EVENT'

        ics = f"""BEGIN:VEVENT
UID:{self.uid}
DTSTAMP:{dtstamp}
DTSTART:{dtstart}
DTEND:{dtend}
SUMMARY:{summary}
DESCRIPTION:{description}
URL:{self.url}
LOCATION:{location}
CATEGORIES:{categories}
END:VEVENT
"""
        return ics

    def is_valid(self) -> bool:
        """Check if event meets criteria"""
        # Must have a real title
        if not self.title or len(self.title) < 2:
            return False

        # Must be in future or today
        if self.start.date() < TODAY.date():
            return False

        # Must be within cutoff
        if self.start.date() > CUTOFF_DATE.date():
            return False

        # Must be in target cities
        has_target = any(city in self.location for city in TARGET_CITIES)
        if not has_target:
            return False

        # Must not contain exclude keywords
        text = f"{self.description} {self.title} {self.location}".lower()
        for keyword in EXCLUDE_KEYWORDS:
            if keyword.lower() in text:
                return False

        return True

class EventScraper:
    def __init__(self):
        self.events = {}  # Use dict to avoid duplicates by UID
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })

    def add_event(self, event: Event) -> bool:
        """Add event if valid, returns True if added"""
        if event.is_valid():
            # Check for duplicates
            if event.uid not in self.events:
                self.events[event.uid] = event
                return True
        return False

    def parse_date_de(self, date_str: str) -> Optional[datetime]:
        """Parse German date format like '3.11.' or '3.11.2026'"""
        if not date_str:
            return None

        # Clean up the string
        date_str = date_str.strip().rstrip('.')

        # Try various formats
        formats = [
            '%d.%m.%Y',
            '%d.%m',
        ]

        for fmt in formats:
            try:
                dt = datetime.strptime(date_str, fmt)
                # If no year provided, assume current or next year
                if dt.year == 1900:  # Default year from %d.%m format
                    if dt.month < TODAY.month or (dt.month == TODAY.month and dt.day < TODAY.day):
                        dt = dt.replace(year=TODAY.year + 1)
                    else:
                        dt = dt.replace(year=TODAY.year)
                return dt
            except ValueError:
                continue

        return None

    def scrape_hinterland_rocks(self) -> List[Event]:
        """Scrape from hinterland-rocks.de - events are in meta description"""
        events = []
        url = "https://www.hinterland-rocks.de/clubland/ulm/"
        try:
            response = self.session.get(url, timeout=15)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            # Get meta description which contains event listings
            meta_desc = soup.find('meta', {'name': 'twitter:description'})
            if meta_desc and meta_desc.get('content'):
                content = meta_desc['content']

                # Parse event listings like "3.11. Mother's Cake (Alternative-Rock/A)"
                # Pattern: day.month. followed by event name in parentheses
                pattern = r'(\d{1,2}\.\d{1,2}\.?)\s+([^(]+?)\s*\(([^)]*)\)'

                for match in re.finditer(pattern, content):
                    date_str = match.group(1)
                    title = match.group(2).strip()
                    genres = match.group(3).strip()

                    start_date = self.parse_date_de(date_str)
                    if start_date and title:
                        # Determine location from context
                        location = "Roxy, Ulm"
                        if any(x in content[max(0, match.start()-100):match.start()] for x in ['Sauschdall']):
                            location = "Sauschdall, Ulm"
                        elif any(x in content[max(0, match.start()-100):match.start()] for x in ['CAT']):
                            location = "CAT, Ulm"
                        elif any(x in content[max(0, match.start()-100):match.start()] for x in ['Hexenhaus']):
                            location = "Hexenhaus, Ulm"

                        event = Event(
                            title=title,
                            start=start_date.replace(hour=20),  # Default 8 PM
                            end=None,
                            location=location,
                            description=genres,
                            url=url,
                            categories=['CONCERT', genres.split('/')[0].strip().upper()[:10]]
                        )
                        self.add_event(event)
                        events.append(event)

                print(f"  Parsed {len(events)} events from meta description")
        except Exception as e:
            print(f"  Error: {e}")

        return events

    def scrape_sauschdall(self) -> List[Event]:
        """Scrape from sauschdall.de"""
        events = []
        url = "https://www.sauschdall.de/"
        try:
            response = self.session.get(url, timeout=15)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            # Look for event patterns in text
            text = soup.get_text()

            # Pattern for "13.11. Event Name (Genre)"
            pattern = r'(\d{1,2}\.\d{1,2}\.?)\s+([^(\n]+?)\s*\(([^)]*)\)'

            for match in re.finditer(pattern, text):
                date_str = match.group(1)
                title = match.group(2).strip()
                genres = match.group(3).strip()

                if title and 'veranstaltung' not in title.lower() and len(title) > 2:
                    start_date = self.parse_date_de(date_str)
                    if start_date:
                        event = Event(
                            title=title,
                            start=start_date.replace(hour=21),  # Sauschdall events usually at 9 PM
                            end=None,
                            location="Sauschdall, Ulm",
                            description=genres,
                            url=url,
                            categories=['CONCERT', 'MUSIC']
                        )
                        self.add_event(event)
                        events.append(event)
        except Exception as e:
            print(f"  Error: {e}")

        return events

    def scrape_dasgold(self) -> List[Event]:
        """Scrape from dasgold.org"""
        events = []
        url = "https://dasgold.org"
        try:
            response = self.session.get(url, timeout=15)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            text = soup.get_text()

            # Look for event patterns
            pattern = r'(\d{1,2}\.\d{1,2}\.?)\s+([^(\n]+?)\s*\(([^)]*)\)'

            for match in re.finditer(pattern, text):
                date_str = match.group(1)
                title = match.group(2).strip()
                genres = match.group(3).strip()

                if title and len(title) > 3:
                    start_date = self.parse_date_de(date_str)
                    if start_date:
                        event = Event(
                            title=title,
                            start=start_date.replace(hour=20),
                            end=None,
                            location="Gold, Neu-Ulm",
                            description=genres,
                            url=url,
                            categories=['CONCERT']
                        )
                        self.add_event(event)
                        events.append(event)
        except Exception as e:
            print(f"  Error: {e}")

        return events

    def scrape_hemperium(self) -> List[Event]:
        """Scrape from hemperium.de"""
        events = []
        url = "https://www.hemperium.de/?post_type=tribe_events"
        try:
            response = self.session.get(url, timeout=15)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            # Look for links that might be events
            links = soup.find_all('a', href=True)

            for link in links:
                text = link.get_text().strip()
                href = link.get('href', '')

                # Look for event-like text with dates
                if re.search(r'\d{1,2}\.\d{1,2}', text) or 'event' in href.lower():
                    # Try to extract date and title
                    date_match = re.search(r'(\d{1,2}\.\d{1,2}\.?)', text)
                    if date_match:
                        date_str = date_match.group(1)
                        title = text.replace(date_str, '').strip()

                        if title and len(title) > 2:
                            start_date = self.parse_date_de(date_str)
                            if start_date:
                                event = Event(
                                    title=title,
                                    start=start_date.replace(hour=20),
                                    end=None,
                                    location="Hemperium, Ulm",
                                    description=text,
                                    url=url,
                                    categories=['CONCERT', 'MUSIC']
                                )
                                self.add_event(event)
                                events.append(event)
        except Exception as e:
            print(f"  Error: {e}")

        return events

    def scrape_wilhelmsburg(self) -> List[Event]:
        """Scrape from die-wilhelmsburg.de"""
        events = []
        url = "https://www.die-wilhelmsburg.de/events/"
        try:
            response = self.session.get(url, timeout=15)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            # Look for event titles and dates
            event_elements = soup.find_all(['h2', 'h3', 'strong', 'a'])

            for elem in event_elements:
                text = elem.get_text().strip()
                if text and len(text) > 5 and re.search(r'\d', text):
                    # Try to find date pattern
                    date_match = re.search(r'(\d{1,2}\.\d{1,2}\.?)', text)
                    if date_match:
                        date_str = date_match.group(1)
                        title = text.replace(date_str, '').strip()

                        if title and len(title) > 2:
                            start_date = self.parse_date_de(date_str)
                            if start_date:
                                event = Event(
                                    title=title,
                                    start=start_date.replace(hour=19),
                                    end=None,
                                    location="Wilhelmsburg, Ulm",
                                    description=text,
                                    url=url,
                                    categories=['EVENT', 'MUSIC']
                                )
                                self.add_event(event)
                                events.append(event)
        except Exception as e:
            print(f"  Error: {e}")

        return events

    def scrape_aegis(self) -> List[Event]:
        """Scrape from aegis-literatur.buchhandlung.de"""
        events = []
        url = "https://aegis-literatur.buchhandlung.de/shop/magazine/152252/veranstaltungen.html"
        try:
            response = self.session.get(url, timeout=15)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            text = soup.get_text()

            # Look for concert/event patterns
            pattern = r'(\d{1,2}\.\d{1,2}\.?)\s+([^(\n]+?)\s*\(([^)]*)\)'

            for match in re.finditer(pattern, text):
                date_str = match.group(1)
                title = match.group(2).strip()
                genres = match.group(3).strip()

                if title and 'concerts' not in title.lower() and len(title) > 2:
                    start_date = self.parse_date_de(date_str)
                    if start_date:
                        event = Event(
                            title=title,
                            start=start_date.replace(hour=19, minute=30),  # Aegis events at 7:30 PM
                            end=None,
                            location="Aegis Cafe, Ulm",
                            description=genres,
                            url=url,
                            categories=['CONCERT', 'MUSIC']
                        )
                        self.add_event(event)
                        events.append(event)
        except Exception as e:
            print(f"  Error: {e}")

        return events

    def scrape_radio7(self) -> List[Event]:
        """Scrape from radio7.de"""
        events = []
        url = "https://www.radio7.de/zuhause/veranstaltungen"
        try:
            response = self.session.get(url, timeout=15)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            text = soup.get_text()

            # Filter for music-related events only
            pattern = r'(\d{1,2}\.\d{1,2}\.?)\s+([^(\n]+?)\s*\(([^)]*)\)'

            for match in re.finditer(pattern, text):
                date_str = match.group(1)
                title = match.group(2).strip()
                genres = match.group(3).strip()

                # Only music events, no sports or Landesgartenschau
                if any(word in f"{title} {genres}".lower() for word in ['musik', 'konzert', 'rock', 'pop', 'jazz', 'band']):
                    if not any(word in f"{title} {genres}".lower() for word in ['sport', 'garten', 'landes']):
                        start_date = self.parse_date_de(date_str)
                        if start_date:
                            event = Event(
                                title=title,
                                start=start_date.replace(hour=20),
                                end=None,
                                location="Ulm",
                                description=genres,
                                url=url,
                                categories=['MUSIC', 'CONCERT']
                            )
                            self.add_event(event)
                            events.append(event)
        except Exception as e:
            print(f"  Error: {e}")

        return events

    def scrape_urknall(self) -> List[Event]:
        """Scrape from urknall-weltall-leben.de"""
        events = []
        url = "https://www.urknall-weltall-leben.de/vortraege.html"
        try:
            response = self.session.get(url, timeout=15)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            text = soup.get_text()

            # Look for lecture patterns
            pattern = r'(\d{1,2}\.\d{1,2}\.?)\s+([^(\n]+?)(?:\(([^)]*)\))?'

            for match in re.finditer(pattern, text):
                date_str = match.group(1)
                title = match.group(2).strip()
                topic = match.group(3) if match.group(3) else ''

                if title and len(title) > 3 and not any(x in title.lower() for x in ['navigation', 'seite', 'menu']):
                    start_date = self.parse_date_de(date_str)
                    if start_date:
                        event = Event(
                            title=title,
                            start=start_date.replace(hour=19),
                            end=None,
                            location="Urknall, Ulm",
                            description=topic,
                            url=url,
                            categories=['LECTURE', 'SCIENCE']
                        )
                        self.add_event(event)
                        events.append(event)
        except Exception as e:
            print(f"  Error: {e}")

        return events

    def scrape_all(self) -> int:
        """Scrape all sources and add valid events"""
        scrapers = [
            ('hinterland-rocks.de', self.scrape_hinterland_rocks),
            ('sauschdall.de', self.scrape_sauschdall),
            ('dasgold.org', self.scrape_dasgold),
            ('hemperium.de', self.scrape_hemperium),
            ('wilhelmsburg', self.scrape_wilhelmsburg),
            ('aegis', self.scrape_aegis),
            ('radio7.de', self.scrape_radio7),
            ('urknall', self.scrape_urknall),
        ]

        added_count = 0
        for name, scraper_func in scrapers:
            print(f"Scraping {name}...")
            events = scraper_func()
            added_count += len([e for e in events if e in self.events.values()])

        return len(self.events)

    def write_ics(self, filepath: str):
        """Write events to ICS file"""
        ics_header = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//RssCalender//Events rund um Ulm//DE
CALSCALE:GREGORIAN
METHOD:PUBLISH
X-WR-CALNAME:Events rund um Ulm
X-WR-TIMEZONE:Europe/Berlin
X-WR-CALDESC:Automatisch generierte Event-Liste fur Ulm und Neu-Ulm - Updated """ + datetime.now().strftime("%B %d, %Y") + """

"""

        ics_footer = "END:VCALENDAR\n"

        ics_content = ics_header

        # Sort events by date
        sorted_events = sorted(self.events.values(), key=lambda e: e.start)
        for event in sorted_events:
            ics_content += event.to_ics() + "\n"

        ics_content += ics_footer

        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(ics_content)

        print(f"\nWrote {len(self.events)} events to {filepath}")

def main():
    scraper = EventScraper()
    total = scraper.scrape_all()
    print(f"\nTotal unique events collected: {total}")
    scraper.write_ics('events.ics')

if __name__ == '__main__':
    main()
