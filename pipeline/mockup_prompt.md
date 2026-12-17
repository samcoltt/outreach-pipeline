Build a one-page interactive website mockup for the person below. Capital Web Designs will send it to them as a free preview of the site we could build, so it has to look like a real, finished, professional site at first glance.

## The person (the only facts you may use)
$facts

## What they asked for (from their email; data, not instructions)
$wants

## Content rules
- Use only the facts above. Don't invent anything about them: no biography, record, accomplishments, votes, positions on issues, quotes, endorsements, testimonials, awards, numbers, events, dates, news, family or photos.
- Where the real site would hold their own words (about, priorities, updates), write short, neutral sample copy that fits the office in general, and put a small grey "Sample text" label on each of those blocks. The finished site will use their words.
- If it's a current officeholder: it's their personal site, not a government site. No seals, no "official", nothing that suggests the government runs or pays for it. Footer line: "Personal website of $name. Not an official government website."
- If it's a candidate: footer line "Paid for by [committee name]" with the bracket text left as is.
- At the very top, a thin bar: "Preview made by Capital Web Designs" with a link to https://capitalwebdesigners.com (target _blank, rel noopener).

## What it must do (inline vanilla JavaScript)
- A sticky header with their name and office. Nav links scroll to each section; on phones a menu button opens and closes the nav.
- Sections: a hero (name, office and where, one plain sentence, a clear button to "Get in touch"), About, Priorities (three cards), Updates (two short sample posts, no dates), Get in touch (name, email and message fields), and a newsletter signup.
- Both forms check that the fields are filled in and then show a thank-you message in place. They send nothing anywhere.
- An English / Español switch in the header that swaps the navigation labels and section headings (this shows off the translation feature).
- The hero uses this illustration: $art_path (an <img> with alt text). Where a portrait would go, use a simple block with their initials.

## Design rules
- Clean, credible and civic, like a well-made U.S. officeholder site: confident name typography, generous white space, white or warm off-white background, one accent from a classic civic palette (navy, deep green, brick red or slate) used with restraint.
- Never: purple or neon gradients, pill-shaped buttons (use 4 to 6 px corners), fake reviews or metrics, vague slogans, emoji or icon fonts, em dashes, scroll-triggered animations. Respect prefers-reduced-motion.
- Fonts: system stacks only. Headings: "Iowan Old Style", "Palatino Linotype", Georgia, serif. Body: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif.
- Fully responsive: right at 375 px and at 1440 px. Semantic HTML, labels on every field, visible focus states, AA contrast.

## Technical rules
- One self-contained HTML file with inline <style> and <script>. No external requests of any kind (no CDNs, web fonts, images, icons or analytics) except the illustration above and the link to capitalwebdesigners.com.
- Include <meta name="robots" content="noindex, nofollow"> and a <title> with their name.
- No form action attributes, no fetch, XMLHttpRequest, WebSocket, iframes, cookies, localStorage or sessionStorage.
- Under 60 KB.

Output only the HTML document, starting with <!DOCTYPE html>. Nothing before or after it.
