# Web pages and app screens
words: website, web page, landing, page, app, screen, ui, design, layout, html

## Must
- The first screen says what it is, where or who for, and the one thing to do next
- Every button and form really does its job. A form that throws away what people type is worse than no form
- It works at 375 px wide: nothing runs off the side, text is at least 16 px and easy to read, and buttons are easy to tap
- It shows the real thing (products, prices, screens) instead of praising it. No placeholder text, and no invented reviews or numbers

## Good
Task: Landing page for Nana's Braids. Facts: Oxford Street, Osu. Knotless 350 cedis (5 h), cornrows 120 (2 h), twists 250 (4 h), finished the same day. Tuesday to Saturday, 9 to 7. Books on WhatsApp.

```html
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Nana's Braids, Osu: styles and prices</title>
<style>
  body{margin:0;font:18px/1.5 system-ui,sans-serif;color:#231a14;background:#fbf6ef}
  main{max-width:960px;margin:auto;padding:40px 20px 110px}
  h1{font-size:clamp(34px,7vw,60px);line-height:1.08;margin:0 0 12px;max-width:14ch}
  .styles{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:28px 24px;list-style:none;padding:0;margin:36px 0}
  .styles img{width:100%;aspect-ratio:4/5;object-fit:cover;border-radius:10px;background:#e6d8c6}
  .styles b{display:block;margin-top:10px}
  .book{position:fixed;inset:auto 0 0;padding:12px 20px;background:#fbf6ef;border-top:1px solid #dccbb6}
  .book a{display:block;max-width:420px;margin:auto;padding:15px;border-radius:10px;text-align:center;font-weight:700;color:#fff;background:#8a3414;text-decoration:none}
  .book a:focus-visible{outline:3px solid #231a14;outline-offset:3px}
</style>
</head>
<body>
<main>
  <h1>Braids in Osu, finished the same day.</h1>
  <p>Pick a style, see the price, and book on WhatsApp.</p>
  <ul class="styles">
    <li><img src="knotless.jpg" alt="Waist-length knotless braids"><b>Knotless braids</b>350 cedis, about 5 hours</li>
    <li><img src="cornrows.jpg" alt="Straight-back cornrows"><b>Cornrows</b>120 cedis, about 2 hours</li>
    <li><img src="twists.jpg" alt="Shoulder-length twists"><b>Twists</b>250 cedis, about 4 hours</li>
  </ul>
  <p>Open Tuesday to Saturday, 9 am to 7 pm. <a href="https://maps.google.com/?q=Oxford+Street+Osu+Accra">Oxford Street, Osu</a></p>
</main>
<div class="book"><a href="https://wa.me/233000000000?text=Hi%20Nana%2C%20I%27d%20like%20to%20book%20">Book on WhatsApp</a></div>
</body>
</html>
```
What I tested: at 375 px and 1440 px nothing runs off the side. The button stays in view while you scroll and opens WhatsApp with the first words typed. Still needed from you: three photos and your real WhatsApp number.

Why it is good: a visitor knows what it is, what it costs and how to book without scrolling back. The one strong colour marks the one action, and it says what is still missing.

## Weak
Task: Landing page for Nana's Braids. (same facts)

```html
<section class="hero" style="width:1200px;background:linear-gradient(135deg,#7c3aed,#ec4899)">
  <h1>Where Beauty Meets Artistry</h1>
  <p style="color:#d8b4fe;font-size:14px">Premium braiding experiences crafted with passion</p>
  <a class="btn" href="#">Book Now</a> <a class="btn" href="#">Learn More</a>
</section>
<section class="cards">
  <div>Expert Stylists</div><div>Quality Products</div><div>Relaxing Space</div>
</section>
<blockquote>"The best salon in Accra!" Ama K.</blockquote>
```
The page is modern and responsive, with a bold hero, feature cards and social proof.

Why it is weak: in a screenshot it looks finished. But both buttons go nowhere, it leaves out the prices, place and hours it was given, Ama K. is invented, and the fixed 1200 px width runs off every phone, so "responsive" is untrue.
