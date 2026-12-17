"""Static organisation websites served by the fixture server (tests only). HOST/LOCALHOST are substituted at serve time.
LOCALHOST resolves to the same machine but is a *different host name*, so it plays the part of a third-party domain."""

HELIOS = {
"/site/": """<html><head><title>Helios Solar Research | Home</title>
<meta name="description" content="Helios builds perovskite solar modules and runs a materials research programme.">
<meta property="og:site_name" content="Helios Energy Labs">
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization","name":"Helios Solar Research",
"description":"Helios Solar Research develops thin-film solar cells and storage.","foundingDate":"2011-04-01",
"numberOfEmployees":{"@type":"QuantitativeValue","value":45},
"address":{"@type":"PostalAddress","addressLocality":"Coimbatore","addressRegion":"Tamil Nadu","addressCountry":"IN"}}</script></head>
<body><nav><a href="/site/about">About us</a><a href="/site/products">Products</a><a href="/site/research">Research</a>
<a href="/site/news">News</a><a href="/site/careers">Careers</a><a href="/site/contact">Contact</a>
<a href="/site/private/team">Our team</a><a href="http://LOCALHOST/elsewhere/news">Partner news</a></nav>
<p>Helios builds solar energy technology: photovoltaic modules, battery storage and renewable energy research.</p></body></html>""",
"/site/about": "<html><body><h1>About Helios</h1><p>Helios was founded in 2012 by physicists. We have 45 employees and a research lab working on solar, photovoltaic and battery technology and renewable energy.</p></body></html>",
"/site/products": """<html><body><h1>Products</h1><h2>Our Products</h2><ul><li><a href="/site/products/modules">Perovskite modules</a></li><li>Solar trackers</li><li>Energy storage systems</li></ul>
<h2>Our Teams</h2><ul><li>Materials Science</li><li>Device Engineering</li><li>Policy &amp; Outreach</li><li>Finance and Operations</li></ul></body></html>""",
"/site/research": "<html><body><h1>Research</h1><h2>Research projects</h2><ul><li>Thin-film perovskite stability</li><li>Field-enhanced carrier extraction</li></ul></body></html>",
"/site/news": """<html><body><h1>News</h1>
<article><h2>Helios opens Chennai lab</h2><a href="/site/news/1">Read</a><time datetime="2026-10-01">1 Oct 2026</time></article>
<article><h2>New storage partnership announced</h2><a href="/site/news/2">Read</a><time datetime="2026-09-12">12 Sep 2026</time></article></body></html>""",
"/site/careers": """<html><body><h1>Careers</h1><p>We hire engineers and analysts. We run a summer internship programme for students: eligibility - currently enrolled undergraduates;
duration 8-12 weeks; how to apply is explained on the programme page; deadline 31 January.</p>
<a href="/site/internships">Student internships</a> <a href="https://boards.greenhouse.io/helios">Current vacancies</a><p>Email careers@helios.test</p></body></html>""",
"/site/internships": """<html><body><h1>Internship programme</h1><p>Our internship programme runs each summer. Interns join Materials Science or Device Engineering.
Eligibility: currently enrolled students. Duration: 8 weeks. How to apply: submit your application online. Application deadline: 31 January.</p></body></html>""",
"/site/contact": """<html><body><h1>Contact</h1><p><a href="mailto:info@helios.test">info@helios.test</a></p>
<div class="person"><b>Priya Nair</b>, University Relations Manager - <a href="mailto:priya.nair@helios.test">priya.nair@helios.test</a></div>
<div class="person"><b>Ravi Kumar</b>, Head Chef - <a href="mailto:ravi.kumar@helios.test">ravi.kumar@helios.test</a></div></body></html>""",
"/site/private/team": "<html><body>secret team page</body></html>",
"/elsewhere/news": "<html><body>third party page that must never be crawled</body></html>",
"/offsite": None,   # 302 to LOCALHOST/site/ (handled in the server)
}

SPARSE = {"/sparse/": "<html><head><title>Zed Industries</title></head><body><p>Welcome.</p></body></html>"}

OPEN = {
"/open/": '<html><head><title>Open Door Foundation</title></head><body><p>A charity supporting education.</p><a href="/open/careers">Careers</a></body></html>',
"/open/careers": "<html><body><h1>Careers</h1><p>We welcome open applications from students for internships.</p></body></html>",
}

NONE = {
"/none/": '<html><head><title>Plain Widgets Ltd</title></head><body><p>We manufacture widgets.</p><a href="/none/jobs">Jobs</a></body></html>',
"/none/jobs": "<html><body><h1>Jobs</h1><p>We have no current openings. Warehouse hiring only.</p></body></html>",
}

SPEC = {
"/spec/": """<html><head><title>Aurora Perovskite Lab</title></head><body><p>Aurora is a research laboratory working on perovskite solar cells and photovoltaic materials.</p>
<h2>Research projects</h2><ul><li>Thin-film perovskite stability</li><li>Carrier extraction in solar cells</li></ul><a href="/spec/careers">Careers</a></body></html>""",
"/spec/careers": "<html><body><h1>Careers</h1><p>We currently have no vacancies for researchers.</p></body></html>",
}

ALL = {**HELIOS, **SPARSE, **OPEN, **NONE, **SPEC}
