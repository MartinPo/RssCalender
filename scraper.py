#!/usr/bin/env python3
import requests
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
import re
from typing import List, Dict, Optional
import uuid
from urllib.parse import urljoin

# Configuration
TODAY = datetime(2026, 11, 11)
CUTOFF_DATE = TODAY + timedelta(days=60)  # Next 2 months
EXCLUDE_KEYWORDS = ['Betei', 'Sport', 'Garten']
TARGET_CITIES = ['Ulm', 'Neu-Ulm', 'Neu Ulm']

class Event:
    def __init__(self, title: str, start: datetime, end: Optional[datetime],
                 location: str, description: str, url: str, categories: List[str]):
        self.title = title
        self.start = start
        self.end = end or start + timedelta(hours=2)
        self.location = location
        self.description = description
        self.url = url
        self.categories = categories
        self.uid = self._generate_uid()

    def _generate_uid(self) -> str:
        """Generate a unique ID based on event data"""
        base = f"{self.title}-{self.start.strftime('%Y-%m-%d')}-{self.location}".lower()
        base = re.sub(r'[^a-z0-9-]', '', base.replace(' ', '-'))
        return f"ulm-event-{base}"

    def to_ics(self) -> str:
        """Convert event to ICS format"""
        dtstamp = datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')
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
        for keyword in EXCLUDE_KEYWORDS:
            if keyword in self.description or keyword in self.title:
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

    def scrape_hinterland_rocks(self) -> List[Event]:
        """Scrape from hinterland-rocks.de"""
        events = []
        url = "https://www.hinterland-rocks.de/clubland/ulm/"
        try:
            response = self.session.get(url, timeout=10)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            # Look for event entries - structure may vary
            event_containers = soup.find_all('div', class_=re.compile(r'event|termin|angebot', re.I))

            for container in event_containers:
                text = container.get_text()
                # Try to extract date and event info
                if re.search(r'\d{1,2}\.\d{1,2}', text):
                    # Found a date-like pattern
                    title = container.find(['h2', 'h3', 'strong'])
                    if title:
                        event = Event(
                            title=title.get_text().strip(),
                            start=datetime.now(),
                            end=None,
                            location="Ulm",
                            description=text[:100],
                            url=url,
                            categories=['CONCERT']
                        )
                        events.append(event)
        except Exception as e:
            print(f"Error scraping hinterland-rocks: {e}")

        return events

    def scrape_sauschdall(self) -> List[Event]:
        """Scrape from sauschdall.de"""
        events = []
        url = "https://www.sauschdall.de/"
        try:
            response = self.session.get(url, timeout=10)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            # Look for event information
            event_sections = soup.find_all(['div', 'section'], class_=re.compile(r'event|programm|termin', re.I))

            for section in event_sections[:5]:  # Limit to first 5 to avoid noise
                text = section.get_text()
                if any(word in text.lower() for word in ['konzert', 'musik', 'jam', 'veranstaltung']):
                    event = Event(
                        title=text[:50],
                        start=datetime.now(),
                        end=None,
                        location="Jazzkeller Sauschdall, Ulm",
                        description=text[:200],
                        url=url,
                        categories=['MUSIC', 'JAMSESSION']
                    )
                    events.append(event)
        except Exception as e:
            print(f"Error scraping sauschdall: {e}")

        return events

    def scrape_dasgold(self) -> List[Event]:
        """Scrape from dasgold.org"""
        events = []
        urls = [
            "https://dasgold.org/concerts.html",
            "https://dasgold.org"
        ]
        for url in urls:
            try:
                response = self.session.get(url, timeout=10)
                response.encoding = 'utf-8'
                soup = BeautifulSoup(response.text, 'html.parser')

                # Look for event entries
                links = soup.find_all('a', href=re.compile(r'concert|event|termin', re.I))

                for link in links[:3]:  # Limit
                    text = link.get_text().strip()
                    if text and len(text) > 3:
                        event = Event(
                            title=text,
                            start=datetime.now(),
                            end=None,
                            location="Gold, Neu-Ulm",
                            description=text,
                            url=url,
                            categories=['CONCERT']
                        )
                        events.append(event)
            except Exception as e:
                print(f"Error scraping dasgold ({url}): {e}")

        return events

    def scrape_radio7(self) -> List[Event]:
        """Scrape from radio7.de"""
        events = []
        url = "https://www.radio7.de/zuhause/veranstaltungen"
        try:
            response = self.session.get(url, timeout=10)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            # Look for music-related events
            event_blocks = soup.find_all(['div', 'article'], class_=re.compile(r'event|veranstaltung|programm', re.I))

            for block in event_blocks[:5]:
                text = block.get_text()
                # Filter for music-related
                if any(word in text.lower() for word in ['musik', 'konzert', 'rock', 'pop', 'jazz']):
                    if 'sport' not in text.lower() and 'garten' not in text.lower():
                        event = Event(
                            title=text[:60],
                            start=datetime.now(),
                            end=None,
                            location="Ulm",
                            description=text[:150],
                            url=url,
                            categories=['MUSIC']
                        )
                        events.append(event)
        except Exception as e:
            print(f"Error scraping radio7: {e}")

        return events

    def scrape_hemperium(self) -> List[Event]:
        """Scrape from hemperium.de"""
        events = []
        url = "https://www.hemperium.de/?post_type=tribe_events"
        try:
            response = self.session.get(url, timeout=10)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            # Look for event links/info
            event_items = soup.find_all(['div', 'article'], class_=re.compile(r'event|tribe-event|termin', re.I))

            for item in event_items[:5]:
                title_elem = item.find(['h2', 'h3', 'a'])
                if title_elem:
                    text = item.get_text()
                    event = Event(
                        title=title_elem.get_text().strip(),
                        start=datetime.now(),
                        end=None,
                        location="Hemperium, Ulm",
                        description=text[:200],
                        url=url,
                        categories=['CONCERT', 'MUSIC']
                    )
                    events.append(event)
        except Exception as e:
            print(f"Error scraping hemperium: {e}")

        return events

    def scrape_wilhelmsburg(self) -> List[Event]:
        """Scrape from die-wilhelmsburg.de"""
        events = []
        url = "https://www.die-wilhelmsburg.de/events/"
        try:
            response = self.session.get(url, timeout=10)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            # Look for events
            event_items = soup.find_all(['div', 'article', 'li'], class_=re.compile(r'event|termin', re.I))

            for item in event_items[:5]:
                text = item.get_text()
                if len(text) > 5:
                    event = Event(
                        title=text[:80],
                        start=datetime.now(),
                        end=None,
                        location="Wilhelmsburg, Ulm",
                        description=text[:150],
                        url=url,
                        categories=['EVENT', 'MUSIC']
                    )
                    events.append(event)
        except Exception as e:
            print(f"Error scraping wilhelmsburg: {e}")

        return events

    def scrape_aegis(self) -> List[Event]:
        """Scrape from aegis-literatur.buchhandlung.de"""
        events = []
        url = "https://aegis-literatur.buchhandlung.de/shop/magazine/152252/veranstaltungen.html"
        try:
            response = self.session.get(url, timeout=10)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            # Look for event entries - typically in concert category
            event_items = soup.find_all(['div', 'article', 'li'], class_=re.compile(r'event|concert|termin', re.I))

            for item in event_items[:5]:
                text = item.get_text()
                if 'konzert' in text.lower() or 'jam' in text.lower():
                    event = Event(
                        title=text[:80],
                        start=datetime.now(),
                        end=None,
                        location="Aegis Cafe, Ulm",
                        description=text[:150],
                        url=url,
                        categories=['CONCERT', 'MUSIC']
                    )
                    events.append(event)
        except Exception as e:
            print(f"Error scraping aegis: {e}")

        return events

    def scrape_urknall(self) -> List[Event]:
        """Scrape from urknall-weltall-leben.de"""
        events = []
        url = "https://www.urknall-weltall-leben.de/vortraege.html"
        try:
            response = self.session.get(url, timeout=10)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')

            # Look for lectures/events
            event_items = soup.find_all(['div', 'li', 'article'])

            for item in event_items[:5]:
                text = item.get_text()
                if text and len(text) > 10:
                    event = Event(
                        title=text[:80],
                        start=datetime.now(),
                        end=None,
                        location="Ulm",
                        description=text[:150],
                        url=url,
                        categories=['LECTURE']
                    )
                    events.append(event)
        except Exception as e:
            print(f"Error scraping urknall: {e}")

        return events

    def scrape_all(self) -> int:
        """Scrape all sources and add valid events"""
        scrapers = [
            self.scrape_hinterland_rocks,
            self.scrape_sauschdall,
            self.scrape_dasgold,
            self.scrape_radio7,
            self.scrape_hemperium,
            self.scrape_wilhelmsburg,
            self.scrape_aegis,
            self.scrape_urknall,
        ]

        added_count = 0
        for scraper_func in scrapers:
            print(f"Scraping {scraper_func.__name__}...")
            events = scraper_func()
            for event in events:
                if self.add_event(event):
                    added_count += 1
                    print(f"  Added: {event.title}")
            print(f"  Found {len(events)} events, {added_count} added so far")

        return added_count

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
    added = scraper.scrape_all()
    print(f"\nTotal events added: {added}")
    scraper.write_ics('events.ics')

if __name__ == '__main__':
    main()
