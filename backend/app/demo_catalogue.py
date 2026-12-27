"""Published public catalogue for the five seeded companies.

Every company, service, package, price, policy, FAQ, testimonial and owner
profile in this module is persisted catalogue content used by the public
customer directory and AI answers. The seed only ever applies this data to
companies marked ``is_demo``.

The module keeps the existing service/package codes while adding detailed
catalogue fields (features, deliverables, durations, requirements, terms and
pricing notes).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


def _svc(
    code: str,
    name: str,
    category: str,
    description: str,
    full: str,
    features: List[str],
    deliverables: List[str],
    duration: str,
    requirements: List[str],
    terms: str,
    *,
    price_note: str = "Fixed-scope package pricing.",
    quote: bool = False,
    order: int = 0,
) -> Dict[str, Any]:
    return {
        "code": code,
        "name": name,
        "category": category,
        "description": description,
        "full_description": full,
        "features": features,
        "deliverables": deliverables,
        "duration": duration,
        "requirements": requirements,
        "terms": terms,
        "price_note": price_note,
        "is_quote_based": quote,
        "sort_order": order,
    }


def _pkg(
    service: str,
    code: str,
    name: str,
    price_cents: Optional[int],
    description: str,
    features: List[str],
    deliverables: List[str],
    duration: str,
    *,
    revisions: str = "Two revision rounds included.",
    requirements: List[str] | None = None,
    terms: str = "50% deposit to start; balance before launch.",
    pricing_note: str = "One-time fixed package price.",
    quote: bool = False,
    order: int = 0,
) -> Dict[str, Any]:
    # Quote-based packages carry no invented price (NULL); fixed packages must
    # always have a positive price, preventing accidental zero/negative rows.
    if quote:
        if price_cents is not None:
            raise ValueError(
                f"Quote-based package {code!r} must not define a numeric price."
            )
    elif not isinstance(price_cents, int) or isinstance(price_cents, bool) or price_cents <= 0:
        raise ValueError(
            f"Fixed-price package {code!r} must define a positive price_cents."
        )
    return {
        "service": service,
        "code": code,
        "name": name,
        "price_cents": price_cents,
        "currency": "USD",
        "description": description,
        "features": features,
        "deliverables": deliverables,
        "duration": duration,
        "revisions": revisions,
        "requirements": requirements or [],
        "terms": terms,
        "pricing_note": pricing_note,
        "is_quote_based": quote,
        "sort_order": order,
    }


def _policy(kind: str, title: str, content: str) -> Dict[str, str]:
    return {"kind": kind, "title": title, "content": content}


def _faq(question: str, answer: str) -> Dict[str, str]:
    return _policy("faq", question, answer)


def _testimonial(
    author_name: str, author_role: str, title: str, content: str, rating: int = 5
) -> Dict[str, Any]:
    return {
        "author_name": author_name,
        "author_role": author_role,
        "title": title,
        "content": content,
        "rating": rating,
    }


def _q(
    key: str,
    label: str,
    prompt: str,
    *,
    placeholder: str = "",
    required: bool = False,
    categories: Optional[List[str]] = None,
    services: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Defines a service/package-relevant intake question.

    Questions stay optional unless explicitly marked required. ``categories``
    and ``services`` let the customer portal show only questions relevant to
    the selected catalogue item instead of one generic company-wide form.
    """
    question: Dict[str, Any] = {
        "key": key,
        "label": label,
        "prompt": prompt,
        "placeholder": placeholder,
        "required": required,
    }
    if categories:
        question["categories"] = list(categories)
    if services:
        question["services"] = list(services)
    return question


# ---------------------------------------------------------------------------
# Webora Digital
# ---------------------------------------------------------------------------

WEBORA_SERVICES = [
    _svc("web-dev", "Business Website Development", "Web Development",
         "Marketing websites and company portals built to convert.",
         "We plan, design and build responsive business websites around clear customer journeys, "
         "lead capture and measurable conversion goals. Every project includes content structure, "
         "mobile-first implementation, basic on-page SEO and analytics setup.",
         ["Responsive custom design", "CMS or simple content editing", "Lead forms and analytics", "Basic on-page SEO", "Accessibility and performance baseline"],
         ["Production website", "Sitemap and content map", "Analytics dashboard", "Handover training notes"],
         "2-5 weeks depending on package", ["Business name and brand assets", "Content or copy draft", "Domain/DNS access if existing"],
         "Two revision rounds per package; additional scope is quoted separately."),
    _svc("corporate-websites", "Corporate Websites", "Web Development",
         "Multi-page corporate sites with investor, careers and press sections.",
         "Corporate websites for established companies that need structured information architecture, "
         "multi-language readiness, recruitment pages and integration with CRM or marketing tools.",
         ["Multi-department structure", "Careers and news modules", "CRM/ATS form routing", "Role-based publishing workflow", "Performance budget"],
         ["Corporate website", "Component library", "Editor documentation", "Launch checklist"],
         "4-8 weeks", ["Approved brand guidelines", "Department content owners", "Hosting or infrastructure preferences"],
         "Discovery sign-off is required before build starts."),
    _svc("ecommerce", "E-commerce Websites", "Web Development",
         "Online stores with catalogues, checkout and order flows.",
         "E-commerce builds covering product management, categories, search, cart, checkout, "
         "order management, payment-provider integration and shipping configuration. Suitable for "
         "physical or digital catalogues.",
         ["Product and category management", "Cart and checkout flow", "Order management dashboard", "Payment and shipping integrations", "Inventory basics and tax settings", "Store analytics"],
         ["Storefront", "Admin catalogue setup", "Order management configuration", "Payment/shipping integration notes"],
         "4-7 weeks", ["Product data and images", "Shipping and tax rules", "Payment provider account"],
         "Payment gateway fees are paid directly to the provider; we do not process or hold funds."),
    _svc("custom-web-apps", "Custom Web Applications", "Web Development",
         "Internal tools and customer portals tailored to your workflow.",
         "Custom web applications with authenticated user roles, dashboards, workflow screens and "
         "database-backed reporting. Scope is agreed during discovery and delivered in milestones.",
         ["Role-based access", "Custom workflows and dashboards", "API integrations", "Database design", "Staging and production deployment"],
         ["Discovery specification", "Working application", "Admin documentation", "Deployment runbook"],
         "6-16 weeks", ["Process map and user roles", "Sample data", "Integration access or sandbox credentials"],
         "Change requests outside the signed scope are estimated separately.", quote=True,
         price_note="Custom quotation after discovery."),
    _svc("landing-pages", "Landing Pages", "Web Development",
         "Focused campaign pages built around a single conversion action.",
         "Fast, single-purpose campaign pages with persuasive structure, form validation and conversion tracking. "
         "Delivered ready for your ad or email campaign.",
         ["Single conversion goal", "Copy structure guidance", "Form and CRM/email integration", "A/B-ready sections", "Core Web Vitals pass"],
         ["Published landing page", "Conversion tracking setup", "Editable source files"],
         "5-10 business days", ["Offer details and target audience", "Brand assets", "Form destination"],
         "One page per package unless additional pages are added."),
    _svc("redesign", "Website Redesign", "Web Development",
         "Modernise an existing site without losing content or rankings.",
         "We audit the current site, preserve valuable content and SEO equity, then rebuild the design, "
         "information architecture and performance foundations on a modern stack.",
         ["Content and SEO migration plan", "Redirect mapping", "New visual system", "Performance improvements", "Mobile usability fixes"],
         ["Redesigned website", "Redirect map", "Migration QA report", "Launch support"],
         "3-6 weeks", ["Access to current site and analytics", "Inventory of must-keep content", "Brand direction"],
         "Existing third-party licences remain the client's responsibility."),
    _svc("maintenance", "Website Maintenance", "Web Development",
         "Updates, backups, monitoring and security fixes.",
         "Ongoing care plans covering software updates, backups, uptime monitoring, security patching, "
         "small content edits and a monthly health report.",
         ["Monthly updates and backups", "Uptime and SSL monitoring", "Security patching", "Small content edits", "Monthly health report"],
         ["Monthly maintenance report", "Backup verification log", "Priority support channel"],
         "Monthly retainer", ["Hosting or CMS access", "Named technical contact"],
         "Monthly plans are billed in advance; emergency work outside the plan is quoted."),
    _svc("performance", "Website Performance Optimization", "Web Development",
         "Diagnose and fix slow pages that hurt conversion.",
         "A performance engagement covering Core Web Vitals, image delivery, caching, script loading and "
         "database/query hotspots, with before-and-after measurements.",
         ["Lighthouse/Core Web Vitals audit", "Image and asset optimisation", "Caching and compression", "Script cleanup", "Before/after benchmark"],
         ["Performance audit", "Implemented fixes", "Benchmark report", "Monitoring recommendations"],
         "1-2 weeks", ["Staging or production access", "Analytics baseline", "Typical slow page URLs"],
         "Third-party scripts outside your control may still limit results."),
    _svc("seo", "SEO", "Digital Marketing",
         "Search optimisation across technical, content and local signals.",
         "A structured SEO programme combining technical fixes, keyword and intent research, content "
         "recommendations and monthly reporting tied to real search performance.",
         ["Keyword and intent research", "On-page optimisation", "Technical SEO checks", "Content recommendations", "Monthly ranking and traffic report"],
         ["SEO audit", "Keyword map", "Monthly report", "Prioritised action plan"],
         "Monthly programme or 8-12 week sprint", ["Analytics and Search Console access", "Website/CMS access", "Business location and target markets"],
         "Search rankings are not guaranteed; results depend on competition and execution."),
    _svc("technical-seo", "Technical SEO", "Digital Marketing",
         "Crawlability, indexing, structured data and site architecture fixes.",
         "Deep technical SEO work for larger or problematic sites: crawl budget, canonicalisation, "
         "indexation, structured data, XML sitemaps, redirects and Core Web Vitals coordination.",
         ["Crawl and index audit", "Canonical/redirect cleanup", "Structured data markup", "Sitemap and robots tuning", "Priority implementation backlog"],
         ["Technical SEO audit", "Implemented fixes (within scope)", "Validation report"],
         "2-4 weeks", ["Search Console access", "CMS or developer access", "Site crawl export if available"],
         "Server-side restrictions may require coordination with your hosting team."),
    _svc("social", "Social Media Management", "Digital Marketing",
         "Content calendars and social campaign management.",
         "Planning and managing your brand's social presence with themed content pillars, "
         "post drafts, scheduling guidance, community replies and monthly performance reviews.",
         ["Monthly content calendar", "Post copy and creative briefs", "Scheduling and publishing", "Community response guidance", "Monthly performance summary"],
         ["Content calendar", "Scheduled posts", "Monthly analytics report"],
         "Monthly retainer", ["Brand assets and tone guide", "Account access or approval workflow", "Product/service updates"],
         "Paid ad spend is separate and paid to the platform."),
    _svc("ads", "Digital Advertising Management", "Digital Marketing",
         "Campaign planning and performance marketing across search and social.",
         "Build, launch and optimise paid campaigns with clear audience definitions, landing page "
         "alignment, conversion tracking and weekly optimisation decisions.",
         ["Campaign strategy and budget plan", "Ad copy and creative briefs", "Conversion tracking", "Audience and keyword setup", "Weekly optimisation and reporting"],
         ["Campaign build", "Tracking setup", "Performance dashboard", "Optimisation log"],
         "Monthly management", ["Ad account access", "Creative assets or production budget", "Landing page or permission to build one"],
         "Media spend is paid directly to ad platforms and is not included."),
    _svc("content-strategy", "Content and Marketing Strategy", "Digital Marketing",
         "A practical plan for what to publish, to whom and why.",
         "Research-backed content and marketing strategy covering audiences, offers, channel mix, "
         "editorial themes, funnel stages and a prioritised 90-day roadmap.",
         ["Audience and offer analysis", "Channel and funnel plan", "Editorial themes", "90-day content roadmap", "Measurement framework"],
         ["Strategy document", "Content calendar", "Measurement dashboard outline"],
         "2-3 weeks", ["Business goals and constraints", "Existing analytics or customer insights", "Subject-matter access"],
         "Strategy does not include production of all planned content unless added."),
    _svc("hosting", "Hosting and Maintenance Packages", "Web Development",
         "Managed hosting, daily backups, patching and support.",
         "Managed hosting on reliable infrastructure with SSL, daily backups, staging support, "
         "patching and a support window for business-critical websites.",
         ["Managed hosting and SSL", "Daily backups with retention", "Staging environment", "Patching and monitoring", "Business-hours support"],
         ["Provisioned hosting", "Backup and recovery plan", "Support runbook"],
         "Monthly or annual", ["Domain/DNS access", "Application or CMS deployment details"],
         "Hosting capacity beyond the plan is quoted separately."),
]

WEBORA_PACKAGES = [
    _pkg("web-dev", "starter-website", "Starter Website", 14900,
         "A five-page marketing site with responsive design and basic SEO.",
         ["Up to 5 pages", "Responsive design", "Contact form", "Basic on-page SEO", "Analytics setup"],
         ["Published website", "Sitemap", "Basic admin handover"],
         "About 2 weeks", revisions="Two revision rounds.", order=1),
    _pkg("web-dev", "business-website", "Business Website", 29900,
         "A larger business site with custom design, blog and analytics setup.",
         ["Up to 12 pages", "Custom design", "Blog/news module", "Lead forms with routing", "Analytics and Search Console setup", "10-page content structure"],
         ["Published website", "Blog setup", "Analytics dashboard", "Admin training call"],
         "3-4 weeks", revisions="Two revision rounds.", order=2),
    _pkg("corporate-websites", "corporate-website", "Corporate Website", 54900,
         "A structured multi-department corporate website.",
         ["Up to 25 pages", "Careers and news sections", "Department content workflows", "Advanced forms and CRM routing", "Performance and accessibility pass"],
         ["Corporate website", "Component library", "Editor documentation", "Launch checklist"],
         "4-6 weeks", revisions="Three revision rounds.", order=3),
    _pkg("ecommerce", "ecommerce-website", "E-commerce Website", 49900,
         "An online store with catalogue, cart, checkout and order management.",
         ["Product and category management", "Cart and checkout", "Order management dashboard", "One payment provider integration", "Shipping and tax configuration", "Store analytics"],
         ["Storefront", "Catalogue and order admin setup", "Payment/shipping configuration", "Store admin handover"],
         "4-6 weeks", revisions="Two revision rounds.",
         requirements=["Product catalogue and images", "Shipping and tax rules", "Payment provider account"],
         order=4),
    _pkg("ecommerce", "ecommerce-growth", "E-commerce Growth Store", 89900,
         "A larger store with advanced merchandising, integrations and reporting.",
         ["Unlimited product categories", "Advanced search and filters", "Customer accounts and order history", "Payment + shipping + email integrations", "Abandoned-cart workflow", "Sales and inventory reporting"],
         ["Storefront", "Integrations", "Operations handbook", "Analytics dashboard"],
         "6-9 weeks", revisions="Three revision rounds.", order=5),
    _pkg("custom-web-apps", "custom-web-app-discovery", "Custom Web App Discovery", 39900,
         "Requirements, user flows, data model and a technical build plan.",
         ["Stakeholder workshops", "User roles and flows", "Data model", "Milestone plan", "Build estimate"],
         ["Discovery report", "Wireframes", "Prioritised backlog"],
         "2 weeks", revisions="One clarification round.", order=6),
    _pkg("custom-web-apps", "custom-web-app-build", "Custom Web Application Build", 299900,
         "A tailored application built in milestones after discovery.",
         ["Role-based authentication", "Custom dashboards and workflows", "API integrations", "Staging and production deployment", "Documentation and handover"],
         ["Working application", "Admin docs", "Deployment runbook"],
         "8-16 weeks", revisions="Scope agreed at discovery.", order=7),
    _pkg("landing-pages", "landing-page", "Conversion Landing Page", 9900,
         "One high-focus campaign page with a single conversion goal.",
         ["One page", "Responsive layout", "Form + email/CRM integration", "Conversion tracking"],
         ["Published page", "Tracking setup"],
         "5-7 business days", revisions="Two revision rounds.", order=8),
    _pkg("landing-pages", "campaign-landing-pages", "Campaign Page Pack", 24900,
         "Three coordinated landing pages for a multi-channel campaign.",
         ["Three pages", "Shared component system", "A/B-ready sections", "Forms and tracking", "Speed optimisation"],
         ["Three published pages", "Tracking setup", "Editable assets"],
         "2 weeks", revisions="Two revision rounds.", order=9),
    _pkg("redesign", "website-redesign", "Website Redesign", 24900,
         "A modernised site with safe content and SEO migration.",
         ["UX/content audit", "New visual design", "Redirect map", "Responsive rebuild", "Performance pass"],
         ["Redesigned website", "Redirect map", "Migration QA report"],
         "3-5 weeks", revisions="Two revision rounds.", order=10),
    _pkg("maintenance", "care-basic", "Website Care Basic", 4900,
         "Updates, backups and monitoring for a small website.",
         ["Monthly updates", "Weekly backups", "Uptime monitoring", "One hour of small edits", "Monthly report"],
         ["Monthly health report", "Backup verification"],
         "Monthly", revisions="Not applicable.", pricing_note="Billed monthly.", order=11),
    _pkg("maintenance", "care-plus", "Website Care Plus", 12900,
         "Priority maintenance with more edit time and security checks.",
         ["Weekly updates", "Daily backups", "Uptime + SSL monitoring", "Security patching", "Three hours of edits", "Monthly report and call"],
         ["Monthly report", "Priority support", "Backup verification"],
         "Monthly", revisions="Not applicable.", pricing_note="Billed monthly.", order=12),
    _pkg("performance", "speed-optimization", "Speed Optimisation Sprint", 19900,
         "A focused performance sprint with measured before/after results.",
         ["Performance audit", "Image/asset optimisation", "Caching and compression", "Script cleanup", "Lighthouse benchmark"],
         ["Audit report", "Implemented fixes", "Before/after benchmark"],
         "1-2 weeks", revisions="One verification round.", order=13),
    _pkg("seo", "seo-starter", "SEO Starter", 29900,
         "Foundation SEO for local and small business websites.",
         ["Keyword and intent research", "On-page optimisation for 10 pages", "Technical baseline", "Google Business Profile guidance", "Monthly report"],
         ["SEO audit", "Keyword map", "Monthly report"],
         "8-week sprint", pricing_note="One-time sprint price.", order=14),
    _pkg("seo", "seo-growth", "SEO Growth Programme", 59900,
         "An ongoing SEO programme with content planning and reporting.",
         ["Up to 25 target pages", "Content briefs each month", "Technical monitoring", "Link opportunities", "Monthly strategy call"],
         ["SEO roadmap", "Content briefs", "Monthly performance report"],
         "Monthly", pricing_note="Billed monthly.", order=15),
    _pkg("technical-seo", "technical-seo-audit", "Technical SEO Audit", 24900,
         "A deep crawl, indexation and structured-data audit with fixes.",
         ["Crawl and index audit", "Canonical/redirect review", "Structured data recommendations", "Sitemap/robots review", "Implementation backlog"],
         ["Technical audit", "Validation report"],
         "2 weeks", revisions="One clarification round.", order=16),
    _pkg("social", "social-starter", "Social Starter", 19900,
         "A monthly content calendar with eight posts and reporting.",
         ["8 posts per month", "Content calendar", "Captions and creative briefs", "Monthly analytics summary"],
         ["Content calendar", "Post drafts", "Monthly report"],
         "Monthly", pricing_note="Billed monthly.", order=17),
    _pkg("social", "social-growth", "Social Growth", 39900,
         "Higher-volume content, scheduling and campaign support.",
         ["16 posts per month", "Scheduling and publishing", "Community response guidance", "Monthly campaign experiment", "Performance review call"],
         ["Content calendar", "Scheduled posts", "Monthly report"],
         "Monthly", pricing_note="Billed monthly.", order=18),
    _pkg("ads", "ads-management", "Ads Management", 34900,
         "Search and social campaign setup and ongoing optimisation.",
         ["Campaign build", "Conversion tracking", "Audience/keyword setup", "Weekly optimisation", "Monthly report"],
         ["Campaign build", "Tracking setup", "Performance report"],
         "Monthly", pricing_note="Management fee only; ad spend is separate.", order=19),
    _pkg("content-strategy", "content-strategy-sprint", "Content Strategy Sprint", 29900,
         "Audience, funnel and 90-day content plan.",
         ["Audience research", "Offer and funnel mapping", "Editorial themes", "90-day roadmap", "Measurement plan"],
         ["Strategy document", "Content calendar"],
         "2-3 weeks", revisions="One review round.", order=20),
    _pkg("hosting", "hosting-managed", "Managed Hosting", 7900,
         "Managed hosting with SSL, backups and monitoring.",
         ["Managed hosting", "SSL certificate", "Daily backups", "Uptime monitoring", "Business-hours support"],
         ["Provisioned hosting", "Backup plan"],
         "Monthly", pricing_note="Billed monthly.", order=21),
]

# ---------------------------------------------------------------------------
# Motionova Studios
# ---------------------------------------------------------------------------

MOTIONOVA_SERVICES = [
    _svc("2d", "2D Animation", "Animation",
         "Illustration-based explainer and character animation.",
         "Frame-by-frame and rigged 2D animation for explainers, social stories and brand films, "
         "including design, animation, sound design and final exports.",
         ["Style frames and animatic", "Character or icon animation", "Sound design and music bed", "Multiple aspect ratios", "Subtitled exports"],
         ["Final animated video", "Project files", "Platform-ready exports"],
         "3-6 weeks", ["Approved script or brief", "Brand assets", "Voice-over or script approval"],
         "Two revision rounds; extra rounds are billed per round."),
    _svc("3d", "3D Animation", "Animation",
         "Modelled and rendered product and brand animation.",
         "3D modelling, look development, lighting, animation and rendering for product stories, "
         "launch films and technical walkthroughs.",
         ["3D modelling and materials", "Lighting and render", "Camera animation", "Sound design", "High-resolution master"],
         ["Final 3D video", "Still renders", "Master export"],
         "4-8 weeks", ["Product references or CAD files", "Story direction", "Brand guidelines"],
         "Complex simulations or licensed assets are quoted separately."),
    _svc("explainer", "Explainer Videos", "Animation",
         "Short scripted videos that explain a product or service clearly.",
         "A complete explainer process from script and storyboard through animation, voice-over timing and sound.",
         ["Script support", "Storyboard", "Animation", "Voice-over timing", "Subtitles"],
         ["Final explainer", "Storyboard", "Subtitled exports"],
         "3-5 weeks", ["Product/service information", "Brand assets", "Approval contacts"],
         "Scriptwriting and professional voice-over are optional add-ons."),
    _svc("motion", "Motion Graphics", "Animation",
         "Animated titles, transitions and social assets.",
         "Motion graphics packages for titles, lower thirds, social posts, presentations and "
         "campaign toolkits with consistent brand motion rules.",
         ["Animated titles/lower thirds", "Transitions", "Social cut-downs", "Template exports", "Brand motion notes"],
         ["Motion graphics pack", "Editable project", "Platform exports"],
         "1-3 weeks", ["Brand assets", "Text/content", "Delivery formats"],
         "Template editing support is included for one session."),
    _svc("character", "Character Design", "Design",
         "Original characters with expression and pose sheets.",
         "Concept exploration, character illustration, expression sheets and pose references "
         "ready for animation or brand use.",
         ["Concept sketches", "Colour studies", "Expression sheet", "Pose sheet", "Turnaround reference"],
         ["Character sheet", "Source files", "Usage notes"],
         "2-4 weeks", ["Character brief", "Audience and tone", "Style references"],
         "Ownership transfers on final payment."),
    _svc("product-animation", "Product Animation", "Animation",
         "Animated product walkthroughs for launches and ads.",
         "Short product animations that explain features, assembly or benefits using supplied "
         "product data, renders and brand assets.",
         ["Product hero animation", "Feature callouts", "Sound design", "Vertical and square cut-downs"],
         ["Final product animation", "Still frames", "Platform exports"],
         "3-6 weeks", ["Product files/images", "Feature priorities", "Brand guidelines"],
         "Physical prototyping is not included."),
    _svc("product-visualization", "Product Visualization", "Animation",
         "Photoreal 3D visuals and animated product views.",
         "Photoreal 3D visualisation for packaging, furniture, electronics and industrial products, "
         "including hero renders and animated feature views.",
         ["3D model preparation", "Photoreal materials", "Studio lighting", "Hero renders", "Turntable animation"],
         ["Render set", "Turntable video", "Source scene files"],
         "4-8 weeks", ["CAD or detailed dimensions", "Material samples/references", "Shot list"],
         "Additional angles or revisions beyond the package are quoted."),
    _svc("logo-animation", "Logo Animation", "Animation",
         "Bring a static logo to life for intros and campaigns.",
         "Animated logo stings with sound design, transparent exports and multiple lengths for "
         "web, social and presentations.",
         ["Logo reveal animation", "Sound design", "Transparent exports", "Three duration variants"],
         ["Logo animation files", "Alpha channel exports", "Usage notes"],
         "1-2 weeks", ["Vector logo", "Brand guidelines", "Preferred style"],
         "Two revision rounds included."),
    _svc("editing", "Video Editing", "Video",
         "Cut, colour and sound for existing footage.",
         "Professional editing of supplied footage into a clear story, including pacing, colour "
         "correction, basic sound balance, captions and export formatting.",
         ["Story assembly", "Colour correction", "Sound balance", "Captions", "Platform exports"],
         ["Edited video", "Caption file", "Final exports"],
         "1-3 weeks", ["Raw footage", "Script or shot notes", "Brand assets"],
         "Extensive motion graphics or reshoots are quoted separately."),
    _svc("storyboarding", "Storyboarding", "Video",
         "Visual storyboards and animatics before production.",
         "Storyboard panels, camera direction, timing notes and a simple animatic to lock the "
         "story before animation or filming begins.",
         ["Script breakdown", "Sketch panels", "Camera and action notes", "Timed animatic"],
         ["Storyboard PDF", "Animatic video"],
         "1-2 weeks", ["Script or concept", "Duration target", "Tone references"],
         "One revision round; further changes are billed hourly."),
    _svc("promo", "Promotional Video Production", "Video",
         "Short marketing videos from concept to final cut.",
         "Promotional video packages covering concept, editing, graphics, music and final delivery. "
         "Live-action filming can be quoted separately.",
         ["Concept and script", "Editing and grading", "Motion titles", "Music licensing guidance", "Platform exports"],
         ["Final promo video", "Cut-down versions", "Caption files"],
         "2-5 weeks", ["Footage or shoot plan", "Brand assets", "Product information"],
         "Licensed stock and music fees are passed through at cost."),
    _svc("creative-ads", "Creative Advertising", "Creative",
         "Ad concepts and produced creative for digital campaigns.",
         "Campaign concepting and production of ad creatives for social, display and video channels, "
         "with variants for testing.",
         ["Campaign concept", "Ad script/storyboard", "Produced video or static variants", "Platform aspect ratios", "Testing variants"],
         ["Campaign concept deck", "Produced ad creatives", "Export pack"],
         "3-5 weeks", ["Campaign objective", "Audience and offer", "Brand guidelines"],
         "Media buying and ad spend are not included."),
    _svc("illustration", "Illustration", "Design",
         "Custom illustrations for digital and print use.",
         "Editorial, explainer and brand illustrations created in a consistent style, delivered "
         "in web and print-ready formats.",
         ["Style direction", "Original illustrations", "Colour and line variants", "Source files", "Usage guidance"],
         ["Illustration set", "Source files", "Export pack"],
         "1-3 weeks", ["Brief and references", "Dimensions/use cases", "Brand colours"],
         "AI-generated imagery is never substituted for commissioned illustration."),
    _svc("graphic", "Graphic Design", "Design",
         "Print and digital visual design.",
         "Graphic design support for social templates, brochures, presentations, packaging labels "
         "and brand collateral.",
         ["Template design", "Print/digital layouts", "Typography hierarchy", "Export preparation"],
         ["Design files", "Print-ready PDFs", "Editable templates"],
         "1-2 weeks", ["Copy and assets", "Brand guidelines", "Print specifications if applicable"],
         "Print production costs are not included."),
]

MOTIONOVA_PACKAGES = [
    _pkg("graphic", "design-starter", "Design Starter Pack", 12900,
         "Logo touch-ups, social templates and a simple brand sheet.",
         ["Logo cleanup", "Five social templates", "One-page brand sheet", "PNG/SVG exports"],
         ["Editable templates", "Export pack"],
         "1-2 weeks", revisions="Two revision rounds.", order=1),
    _pkg("2d", "explainer-2d", "2D Explainer Video", 34900,
         "Up to 60 seconds of scripted 2D animation with voice-over timing.",
         ["Up to 60 seconds", "Storyboard", "2D animation", "Sound design", "1080p master + vertical cut"],
         ["Final video", "Storyboard", "Subtitled exports"],
         "3-4 weeks", revisions="Two revision rounds.", order=2),
    _pkg("2d", "explainer-2d-pro", "2D Explainer Pro", 59900,
         "Up to 120 seconds with custom character animation.",
         ["Up to 120 seconds", "Custom character design", "Premium animation", "Voice-over timing", "Music and sound design", "Four aspect-ratio exports"],
         ["Final video", "Character sheet", "Export pack"],
         "5-7 weeks", revisions="Three revision rounds.", order=3),
    _pkg("3d", "product-3d", "3D Product Animation", 54900,
         "A short 3D product showcase with lighting and render.",
         ["Up to 20 seconds", "3D product model from references", "Studio lighting", "1080p render", "Sound design"],
         ["Final animation", "Still renders"],
         "4-6 weeks", revisions="Two revision rounds.", order=4),
    _pkg("3d", "3d-showcase", "3D Product Showcase Plus", 89900,
         "A longer 3D showcase with multiple scenes and cut-downs.",
         ["Up to 40 seconds", "Three scenes", "Advanced materials and lighting", "Two aspect ratios", "Still render pack"],
         ["Final animation", "Render pack", "Cut-downs"],
         "6-9 weeks", revisions="Three revision rounds.", order=5),
    _pkg("explainer", "explainer-60", "Explainer Video 60s", 34900,
         "A 60-second explainer with script polish, animation and sound.",
         ["Script polish", "Storyboard", "Up to 60 seconds animation", "Sound design", "1080p + square exports"],
         ["Explainer video", "Storyboard", "Captions"],
         "3-5 weeks", revisions="Two revision rounds.", order=6),
    _pkg("motion", "motion-graphics-pack", "Motion Graphics Pack", 19900,
         "Titles, lower thirds and social motion kit.",
         ["Title animation", "Three lower thirds", "Five social motion cards", "Transparent exports", "Customisation guide"],
         ["Motion kit", "Editable project", "Export pack"],
         "1-2 weeks", revisions="Two revision rounds.", order=7),
    _pkg("character", "character-sheet", "Character Design Pack", 29900,
         "Original character with expressions and turnaround.",
         ["Concept exploration", "Final colour illustration", "Six expressions", "Three-pose sheet", "Source files"],
         ["Character sheet", "Source files"],
         "2-4 weeks", revisions="Two concept rounds.", order=8),
    _pkg("product-animation", "product-animation-20", "Product Animation 20s", 44900,
         "A 20-second product animation for launches and ads.",
         ["Up to 20 seconds", "Product model/assembly", "Feature callouts", "Sound design", "Vertical cut-down"],
         ["Final animation", "Still frames"],
         "3-5 weeks", revisions="Two revision rounds.", order=9),
    _pkg("product-visualization", "product-visualization-pack", "Product Visualisation Pack", 69900,
         "Photoreal hero renders and a turntable animation.",
         ["Photoreal 3D model", "Five hero renders", "Turntable animation", "Studio lighting", "Source scene"],
         ["Render set", "Turntable video", "Scene files"],
         "5-7 weeks", revisions="Two revision rounds.", order=10),
    _pkg("logo-animation", "logo-animation", "Logo Animation", 14900,
         "Animated logo sting with sound and transparent exports.",
         ["One logo reveal", "Three durations", "Sound design", "Alpha channel exports"],
         ["Logo animation files", "Usage notes"],
         "1-2 weeks", revisions="Two revision rounds.", order=11),
    _pkg("editing", "video-editing", "Video Editing Package", 14900,
         "Edit up to 10 minutes of supplied footage.",
         ["Up to 10 minutes", "Story assembly", "Colour correction", "Sound balance", "Captions"],
         ["Edited video", "Caption file"],
         "1-2 weeks", revisions="Two revision rounds.", order=12),
    _pkg("storyboarding", "storyboard-pack", "Storyboard & Animatic", 17900,
         "Storyboard panels plus a timed animatic.",
         ["Up to 24 panels", "Camera notes", "Timed animatic", "One revision"],
         ["Storyboard PDF", "Animatic video"],
         "1-2 weeks", revisions="One revision round.", order=13),
    _pkg("promo", "promo-video", "Promotional Video", 24900,
         "A 30-second promotional edit from supplied footage.",
         ["Up to 30 seconds", "Editing and grading", "Motion titles", "Music bed", "Square and vertical cuts"],
         ["Final promo", "Cut-downs", "Captions"],
         "2-3 weeks", revisions="Two revision rounds.", order=14),
    _pkg("promo", "promo-video-pro", "Promotional Video Pro", 49900,
         "A 60-second promo with custom motion graphics.",
         ["Up to 60 seconds", "Custom motion graphics", "Colour grade", "Sound design", "Three platform exports"],
         ["Final promo", "Cut-downs", "Project files"],
         "3-5 weeks", revisions="Three revision rounds.", order=15),
    _pkg("creative-ads", "creative-ad-campaign", "Creative Ad Campaign", 64900,
         "Concepts and produced creative for a multi-channel campaign.",
         ["Two campaign concepts", "Three video ad variants", "Five static variants", "Platform exports", "Testing notes"],
         ["Concept deck", "Ad creative pack"],
         "3-5 weeks", revisions="Two concept rounds.", order=16),
    _pkg("illustration", "illustration-pack", "Illustration Pack", 12900,
         "Three custom illustrations in one style.",
         ["Three illustrations", "Web and print exports", "Source files"],
         ["Illustration set", "Export pack"],
         "1-2 weeks", revisions="Two revision rounds.", order=17),
    _pkg("graphic", "graphic-retainer", "Graphic Design Retainer", 34900,
         "Monthly design support for one brand.",
         ["Up to 12 design requests", "Social/print templates", "Priority queue", "Monthly review"],
         ["Design files", "Monthly report"],
         "Monthly", revisions="Two rounds per request.", pricing_note="Billed monthly.", order=18),
    _pkg("3d", "custom-3d-production", "Custom 3D Production", None,
         "Complex 3D films, simulations and multi-scene productions.",
         ["Custom scope", "Advanced modelling/simulation", "Multiple scenes", "Dedicated production schedule"],
         ["Agreed deliverables", "Source files"],
         "Quoted per project", revisions="Agreed in proposal.", quote=True,
         pricing_note="Custom quotation after creative brief.", order=19),
]

# ---------------------------------------------------------------------------
# Brandora Group
# ---------------------------------------------------------------------------

BRANDORA_SERVICES = [
    _svc("logo", "Logo Design", "Branding",
         "Distinctive marks with usage guidance.",
         "Logo design from discovery and concept exploration through refinement, final files and "
         "basic usage rules for digital and print.",
         ["Discovery questionnaire", "Concept directions", "Refinement", "Final vector files", "Usage guide"],
         ["Logo files (SVG/PNG/PDF)", "Colour variants", "Usage guide"],
         "1-3 weeks", ["Brand name and business description", "Audience and style references", "Existing assets if any"],
         "Ownership transfers on final payment."),
    _svc("identity", "Complete Brand Identity", "Branding",
         "Colour, type, voice and identity systems.",
         "A full visual identity system covering logo suite, colour palette, typography, imagery "
         "direction, stationery and social templates with a brand guide.",
         ["Logo suite", "Colour system", "Typography", "Imagery direction", "Stationery and social templates", "Brand guide"],
         ["Brand guide", "Template pack", "Logo and asset library"],
         "3-5 weeks", ["Brand strategy inputs", "Content examples", "Decision-maker availability"],
         "Two revision rounds per identity milestone."),
    _svc("guidelines", "Brand Guidelines", "Branding",
         "A practical rulebook for consistent brand use.",
         "A concise brand guidelines document for internal teams and agencies: logo usage, colour, "
         "type, tone of voice, layout and channel examples.",
         ["Logo rules", "Colour and type specs", "Voice and tone", "Layout examples", "Do/don't library"],
         ["Brand guidelines PDF", "Editable source", "Asset folder structure"],
         "1-2 weeks", ["Existing identity assets", "Tone of voice samples"],
         "Content beyond the supplied brand assets is quoted separately."),
    _svc("strategy", "Brand Strategy", "Branding",
         "Positioning, audiences and messaging.",
         "Research-led brand strategy covering audience needs, competitive positioning, brand "
         "promise, personality and messaging pillars.",
         ["Stakeholder interviews", "Audience insight", "Competitive landscape", "Positioning statement", "Messaging pillars"],
         ["Brand strategy document", "Messaging framework", "Workshop summary"],
         "2-4 weeks", ["Access to leadership/team", "Customer insights", "Business goals"],
         "Strategy workshops are online by default; travel is separate."),
    _svc("marketing-strategy", "Marketing Strategy", "Growth",
         "A channel and campaign plan tied to business goals.",
         "Marketing strategy covering objectives, audience segments, offer positioning, channel mix, "
         "funnel stages, budget guidance and measurement.",
         ["Goal and KPI definition", "Segment and offer analysis", "Channel plan", "Funnel and content priorities", "Budget and measurement model"],
         ["Marketing strategy document", "90-day action plan", "KPI dashboard outline"],
         "2-3 weeks", ["Current marketing data", "Budget range", "Sales process details"],
         "Media and production budgets are not included."),
    _svc("social-branding", "Social Media Branding", "Branding",
         "A consistent look and voice across social channels.",
         "Social profile setup guidance, visual templates, content pillars and tone guidelines so "
         "every channel reflects one brand.",
         ["Profile optimisation", "Post/story templates", "Content pillars", "Tone guide", "Highlight covers"],
         ["Template kit", "Social brand guide"],
         "1-3 weeks", ["Brand assets", "Channel list", "Audience notes"],
         "Scheduling and ongoing content production are separate services."),
    _svc("growth", "Business Growth Consulting", "Growth",
         "Practical growth planning for small and growing teams.",
         "Growth consulting focused on the biggest revenue constraints: offers, pricing, lead flow, "
         "conversion and retention, with a prioritised execution roadmap.",
         ["Growth diagnostic", "Offer and pricing review", "Acquisition funnel analysis", "Prioritised roadmap", "Monthly accountability review"],
         ["Growth audit", "90-day roadmap", "KPI tracker"],
         "4-week engagement or monthly retainer", ["Revenue and funnel data", "Leadership availability", "Current tools list"],
         "Ad spend and third-party tools are not included."),
    _svc("recruitment", "Recruitment Services", "Recruitment",
         "Hiring process design and candidate sourcing support.",
         "Recruitment support covering role definition, job messaging, sourcing channels, screening "
         "workflows and interview scorecards.",
         ["Role scorecard", "Job advert", "Sourcing plan", "Screening workflow", "Interview kit"],
         ["Hiring playbook", "Job ad pack", "Scorecards"],
         "3-6 weeks", ["Role descriptions", "Compensation range", "Hiring manager availability"],
         "Candidates are not guaranteed; final hiring decisions remain with the client."),
    _svc("positioning", "Business Positioning", "Growth",
         "Sharpen how a business is perceived.",
         "A focused positioning engagement to define who you serve, the problem you solve and why "
         "buyers should choose you over alternatives.",
         ["Customer and competitor interviews", "Positioning canvas", "Value proposition", "Proof points", "Messaging examples"],
         ["Positioning document", "Value proposition guide"],
         "1-3 weeks", ["Access to customers/sales team", "Competitor list", "Offers and pricing"],
         "Customer interviews depend on participant availability."),
    _svc("content-strategy", "Content Strategy", "Growth",
         "Editorial themes and a channel-ready content plan.",
         "Content strategy covering audience questions, funnel mapping, editorial pillars, formats, "
         "cadence and a practical publishing calendar.",
         ["Audience question map", "Funnel content plan", "Editorial pillars", "Format and cadence guide", "90-day calendar"],
         ["Content strategy", "Editorial calendar", "Brief templates"],
         "2 weeks", ["Brand/messaging inputs", "Existing content inventory"],
         "Copywriting and production are quoted separately."),
    _svc("market-research", "Market Research", "Growth",
         "Competitor, customer and demand insight.",
         "Market research combining desk research, competitor mapping and optional customer "
         "interviews to inform strategy and positioning.",
         ["Market landscape", "Competitor mapping", "Customer insight synthesis", "Opportunity assessment", "Recommendations"],
         ["Research report", "Insight summary deck"],
         "2-4 weeks", ["Target market definition", "Known competitors", "Access to customer data/interviews"],
         "Primary research incentives and paid data sources are separate."),
    _svc("campaign-planning", "Campaign Planning", "Growth",
         "Integrated campaign concepts, channels and measurement.",
         "Campaign planning from objective and audience to big idea, channel mix, content assets, "
         "timeline and measurement plan.",
         ["Campaign objective and KPI", "Audience and insight", "Big idea and messaging", "Channel and asset plan", "Timeline and measurement"],
         ["Campaign plan", "Creative brief", "Measurement framework"],
         "2-3 weeks", ["Business objectives", "Budget indication", "Brand assets"],
         "Creative production and media spend are separate."),
    _svc("brand-launch", "Brand Launch & Rollout", "Branding",
         "Coordinate the rollout of a new brand across channels.",
         "Rollout planning and asset adaptation for launching a new identity across web, social, "
         "sales documents and internal teams.",
         ["Rollout roadmap", "Asset adaptation", "Internal launch kit", "Channel checklists", "Launch review"],
         ["Rollout plan", "Launch asset pack", "Team checklist"],
         "3-6 weeks", ["Final brand identity", "Channel access/inventory", "Internal owner"],
         "Website development and paid media are separate services.", quote=True,
         price_note="Quotation after rollout scope review."),
]

BRANDORA_PACKAGES = [
    _pkg("logo", "logo-essentials", "Logo Essentials", 17900,
         "A primary logo, one variation and a small usage guide.",
         ["Two concept directions", "Primary logo", "One variation", "Colour/black/white files", "One-page usage guide"],
         ["Logo files", "Usage guide"],
         "1-2 weeks", revisions="Two concept rounds.", order=1),
    _pkg("logo", "logo-premium", "Logo Premium", 34900,
         "A broader logo suite with responsive marks and stationery.",
         ["Three concept directions", "Primary + responsive marks", "Four variations", "Stationery mockups", "Full usage guide"],
         ["Logo suite", "Stationery files", "Usage guide"],
         "2-3 weeks", revisions="Three concept rounds.", order=2),
    _pkg("identity", "identity-kit", "Brand Identity Kit", 44900,
         "Logo system, colours, typography, templates and a brand guide.",
         ["Logo system", "Colour palette", "Typography", "Business card/letterhead", "Five social templates", "Brand guide"],
         ["Brand guide", "Template pack", "Asset library"],
         "3-4 weeks", revisions="Two revision rounds per milestone.", order=3),
    _pkg("identity", "identity-complete", "Complete Identity System", 79900,
         "A full identity system for multi-channel brands.",
         ["Logo suite", "Colour and type system", "Imagery direction", "Stationery and presentation templates", "Ten social templates", "Voice guidelines", "Brand guide"],
         ["Complete brand guide", "Template library", "Asset library"],
         "4-6 weeks", revisions="Three revision rounds.", order=4),
    _pkg("guidelines", "brand-guidelines", "Brand Guidelines Document", 29900,
         "A practical guidelines document for teams and partners.",
         ["Logo rules", "Colour and type specs", "Voice and tone", "Layout examples", "Channel do/don'ts"],
         ["Brand guidelines PDF", "Editable source"],
         "1-2 weeks", revisions="Two revision rounds.", order=5),
    _pkg("strategy", "brand-strategy-sprint", "Brand Strategy Sprint", 49900,
         "Positioning, audience and messaging in a focused sprint.",
         ["Stakeholder workshop", "Audience and competitor insight", "Positioning statement", "Messaging pillars", "Brand personality"],
         ["Strategy document", "Messaging framework"],
         "2-3 weeks", revisions="One review round.", order=6),
    _pkg("marketing-strategy", "marketing-strategy", "Marketing Strategy Plan", 44900,
         "A channel-agnostic marketing strategy and 90-day plan.",
         ["Goal and KPI workshop", "Audience segments", "Offer and funnel plan", "Channel mix", "90-day action plan"],
         ["Strategy document", "Action plan", "KPI outline"],
         "2-3 weeks", revisions="One review round.", order=7),
    _pkg("social-branding", "social-brand-kit", "Social Brand Kit", 24900,
         "Profiles, templates and content pillars for social channels.",
         ["Profile optimisation", "Five post templates", "Three story templates", "Content pillars", "Tone guide"],
         ["Template kit", "Social brand guide"],
         "1-2 weeks", revisions="Two revision rounds.", order=8),
    _pkg("growth", "growth-consulting", "Growth Consulting Month", 59900,
         "A monthly growth diagnostic and execution sprint.",
         ["Growth diagnostic", "Offer/pricing review", "Funnel analysis", "90-day roadmap", "Two accountability calls"],
         ["Growth audit", "Roadmap", "KPI tracker"],
         "Monthly", pricing_note="Billed monthly.", order=9),
    _pkg("recruitment", "recruitment-sprint", "Recruitment Campaign Sprint", 69900,
         "Positioning, job messaging and a four-week campaign plan.",
         ["Role scorecard", "Job ad and employer messaging", "Sourcing channel plan", "Screening workflow", "Four-week campaign plan"],
         ["Hiring playbook", "Job ad pack", "Campaign plan"],
         "3-4 weeks", revisions="Two revision rounds.", order=10),
    _pkg("recruitment", "recruitment-support", "Recruitment Support Retainer", 89900,
         "Ongoing recruitment process and sourcing support.",
         ["Two active roles", "Sourcing channels", "Screening support", "Interview kits", "Monthly reporting"],
         ["Hiring playbook", "Candidate pipeline report"],
         "Monthly", pricing_note="Billed monthly.", order=11),
    _pkg("positioning", "positioning-workshop", "Positioning Workshop", 29900,
         "A focused positioning statement and value proposition.",
         ["Positioning workshop", "Customer/competitor review", "Positioning canvas", "Value proposition", "Messaging examples"],
         ["Positioning document", "Value proposition guide"],
         "1-2 weeks", revisions="One review round.", order=12),
    _pkg("content-strategy", "content-strategy-plan", "Content Strategy Plan", 34900,
         "Editorial pillars and a 90-day content calendar.",
         ["Audience question map", "Content pillars", "Funnel mapping", "90-day calendar", "Brief templates"],
         ["Strategy document", "Calendar", "Brief templates"],
         "2 weeks", revisions="One review round.", order=13),
    _pkg("market-research", "market-research-report", "Market Research Report", 39900,
         "Competitor and customer insight for a target market.",
         ["Desk research", "Competitor mapping", "Five customer interviews", "Opportunity assessment", "Recommendations"],
         ["Research report", "Insight deck"],
         "2-4 weeks", revisions="One review round.", order=14),
    _pkg("campaign-planning", "campaign-plan", "Campaign Plan", 39900,
         "Concept, channel plan and measurement framework.",
         ["Objective and KPI", "Audience insight", "Big idea", "Channel/asset plan", "Timeline and measurement"],
         ["Campaign plan", "Creative brief"],
         "2-3 weeks", revisions="Two revision rounds.", order=15),
    _pkg("brand-launch", "brand-launch-rollout", "Brand Launch Rollout", None,
         "Full brand rollout coordination across channels.",
         ["Rollout roadmap", "Asset adaptation", "Internal launch kit", "Channel checklists", "Launch review"],
         ["Rollout plan", "Launch asset pack"],
         "Quoted per project", revisions="Agreed in proposal.", quote=True,
         pricing_note="Custom quotation after rollout scope review.", order=16),
]

# ---------------------------------------------------------------------------
# Nexora Technologies
# ---------------------------------------------------------------------------

NEXORA_SERVICES = [
    _svc("software", "Custom Software Development", "Software Engineering",
         "Tailored applications and backends built around your process.",
         "End-to-end custom software development: discovery, architecture, delivery in milestones, "
         "testing, deployment and handover documentation.",
         ["Requirements and architecture", "Milestone delivery", "Automated tests", "Deployment pipeline", "Handover documentation"],
         ["Working software", "Architecture notes", "Runbook and documentation"],
         "6-16 weeks", ["Process and user requirements", "Access to stakeholders", "Integration access"],
         "Fixed-scope packages are priced upfront; larger builds require a custom quotation.", quote=True,
         price_note="Custom quotation after discovery."),
    _svc("saas", "SaaS Application Development", "Software Engineering",
         "Multi-tenant products with billing-ready foundations.",
         "SaaS product engineering covering tenancy, authentication, subscriptions, admin tooling "
         "and scalable backend foundations.",
         ["Multi-tenant data model", "Auth and roles", "Subscription-ready billing hooks", "Admin dashboard", "Observability"],
         ["SaaS MVP", "Admin tools", "Deployment documentation"],
         "8-20 weeks", ["Product definition", "Pricing/billing rules", "Design assets"],
         "Payment provider fees and infrastructure costs are separate.", quote=True,
         price_note="Custom quotation or MVP package."),
    _svc("web-apps", "Web Application Development", "Software Engineering",
         "Browser-based applications and internal tools.",
         "Web application development for dashboards, portals and operational tools using modern "
         "frontend and backend stacks.",
         ["Responsive UI", "Authentication and roles", "REST/JSON APIs", "Database design", "CI-friendly setup"],
         ["Web application", "API documentation", "Deployment guide"],
         "4-10 weeks", ["User stories", "Design or brand assets", "Hosting preference"],
         "Third-party service costs are separate."),
    _svc("mobile-apps", "Mobile Application Development", "Software Engineering",
         "Cross-platform mobile apps for iOS and Android.",
         "Mobile app development with cross-platform UI, offline-friendly flows, push notifications "
         "and backend/API integration.",
         ["Cross-platform UI", "API integration", "Push notifications", "App store preparation", "Crash/analytics setup"],
         ["Mobile app", "Store submission pack", "Backend integration"],
         "8-16 weeks", ["Product requirements", "Store accounts", "Backend/API access"],
         "App store fees are paid by the client.", quote=True,
         price_note="Custom quotation after scoping."),
    _svc("api-development", "API Development", "Software Engineering",
         "Documented, secure APIs for products and partners.",
         "API design and development with authentication, validation, versioning, documentation and "
         "automated tests.",
         ["REST or JSON API", "Authentication/authorisation", "OpenAPI documentation", "Rate limiting", "Automated tests"],
         ["API service", "OpenAPI spec", "Integration guide"],
         "3-8 weeks", ["Endpoint requirements", "Data model", "Security constraints"],
         "Ongoing API hosting is separate."),
    _svc("api", "API Integrations", "Automation",
         "Connect existing systems safely.",
         "Integration development between CRMs, ERPs, payment tools, messaging platforms and custom "
         "systems, including retries, monitoring and error handling.",
         ["Integration mapping", "Secure credential handling", "Retry and error logging", "Webhook support", "Monitoring hooks"],
         ["Working integration", "Integration map", "Operations notes"],
         "2-6 weeks", ["API credentials or sandbox access", "Field mapping rules", "Test accounts"],
         "Third-party API limits and fees are outside our control."),
    _svc("ai", "AI Application Development", "AI",
         "Practical AI features using local or hosted models.",
         "AI application design and engineering: retrieval pipelines, prompt orchestration, guardrails, "
         "evaluation harnesses and human-review flows using models you choose.",
         ["Use-case and risk assessment", "RAG/retrieval pipeline", "Guardrails and evaluation", "Human review workflow", "Cost/latency controls"],
         ["AI feature implementation", "Evaluation report", "Operations documentation"],
         "4-10 weeks", ["Data samples and access", "Model/provider preference", "Privacy constraints"],
         "Model hosting costs are separate; paid AI APIs are optional and client-approved.", quote=True,
         price_note="Custom quotation after discovery."),
    _svc("ai-automation", "AI Workflow Automation", "Automation",
         "Automate repetitive decisions with reviewable AI steps.",
         "Design and build AI-assisted workflows that classify, draft, extract or route work while "
         "keeping human approval where needed.",
         ["Workflow design", "Model integration", "Human approval gates", "Logging and retries", "Monitoring"],
         ["Automated workflow", "Runbook", "Monitoring dashboard"],
         "3-8 weeks", ["Current process map", "Sample documents/requests", "Integration access"],
         "Model usage costs are separate from implementation."),
    _svc("bpm", "Business Process Automation", "Automation",
         "Remove repetitive manual steps across teams.",
         "Business process automation using workflow engines, integrations and internal tools to "
         "reduce manual handoffs and errors.",
         ["Process mapping", "Workflow implementation", "System integrations", "Exception handling", "Team training"],
         ["Automated process", "Process documentation", "Training session"],
         "4-10 weeks", ["Process owner", "System access", "Sample data"],
         "Licences for third-party automation tools are separate."),
    _svc("db-design", "Database Design", "Software Engineering",
         "Reliable schemas, migrations and data models.",
         "Database architecture and modelling covering normalisation, indexing, migrations, reporting "
         "needs and data integrity constraints.",
         ["Entity modelling", "Schema and indexes", "Migration strategy", "Backup/recovery guidance", "Query review"],
         ["Data model", "Migration scripts", "Documentation"],
         "2-5 weeks", ["Business entities and rules", "Existing schema if any", "Reporting requirements"],
         "Database administration is separate unless added."),
    _svc("backend", "Backend Engineering", "Software Engineering",
         "APIs, services and background jobs you can operate.",
         "Backend engineering for APIs, background processing, queued jobs, authentication and "
         "integration layers with observability built in.",
         ["Service architecture", "Background jobs/queues", "Auth and permissions", "Logging and metrics", "Automated tests"],
         ["Backend service", "Architecture docs", "Deployment guide"],
         "5-12 weeks", ["Functional requirements", "Performance expectations", "Deployment environment"],
         "Cloud infrastructure costs are separate."),
    _svc("systems-integration", "System Integrations", "Automation",
         "Make multiple business systems work as one.",
         "Multi-system integration projects coordinating data flow between CRM, finance, support, "
         "commerce and internal tools with monitoring and reconciliation.",
         ["Integration architecture", "Data mapping", "Sync and reconciliation", "Error monitoring", "Rollout plan"],
         ["Integration platform", "Architecture docs", "Monitoring setup"],
         "6-14 weeks", ["System inventory", "API access", "Data ownership rules"],
         "Vendor licence changes are outside our control.", quote=True,
         price_note="Custom quotation after system audit."),
    _svc("maintenance", "Technical Maintenance", "Support",
         "Ongoing fixes, updates and technical support.",
         "Maintenance plans for delivered software: dependency updates, security patches, monitoring, "
         "incident response and a monthly improvement allowance.",
         ["Dependency and security updates", "Monitoring and alerting", "Bug fixes", "Monthly improvement allowance", "Incident response"],
         ["Monthly maintenance report", "Support channel", "Backup verification"],
         "Monthly", ["Repository/deployment access", "Named technical contact"],
         "New features beyond the allowance are quoted separately."),
    _svc("consulting", "Software Consulting", "Advisory",
         "Architecture reviews, technical due diligence and roadmaps.",
         "Independent technical consulting for architecture reviews, team process, build-vs-buy "
         "decisions and delivery planning.",
         ["Architecture review", "Code/process assessment", "Risk register", "Recommendations", "Roadmap workshop"],
         ["Advisory report", "Roadmap", "Workshop summary"],
         "1-4 weeks", ["Access to architecture/code", "Goals and constraints", "Stakeholder availability"],
         "Implementation work is quoted separately."),
    _svc("crm", "CRM Systems", "Software",
         "Customer pipelines, records and reporting.",
         "CRM implementation and customisation for sales pipelines, contact records, activities, "
         "reporting and integration with marketing/support tools.",
         ["Pipeline and stages", "Contact/company records", "Activity tracking", "Dashboards", "Integrations"],
         ["Configured CRM", "Admin guide", "Team training"],
         "3-6 weeks", ["Sales process", "User list and roles", "Existing data export"],
         "Per-seat licences of third-party CRMs are separate."),
]

NEXORA_PACKAGES = [
    _pkg("crm", "crm-starter", "CRM Starter", 39900,
         "Contact pipeline, notes and a simple dashboard.",
         ["Contact and company records", "Pipeline stages", "Notes and tasks", "Simple dashboard", "CSV import"],
         ["Configured CRM", "Admin guide"],
         "3-4 weeks", revisions="Two revision rounds.", order=1),
    _pkg("crm", "crm-team", "CRM Team Edition", 69900,
         "A team CRM with automation, roles and reporting.",
         ["Roles and permissions", "Pipeline automation", "Email integration", "Custom reports", "Data migration"],
         ["Configured CRM", "Automation setup", "Training session"],
         "4-6 weeks", revisions="Two revision rounds.", order=2),
    _pkg("web-apps", "web-app-mvp", "Web Application MVP", 89900,
         "A fixed-scope web application MVP with core workflows.",
         ["Up to five core screens", "Authentication and two roles", "REST API", "Database design", "Staging deployment"],
         ["Working MVP", "API docs", "Deployment guide"],
         "6-9 weeks", revisions="Two revision rounds per milestone.", order=3),
    _pkg("saas", "saas-mvp", "SaaS MVP", 149900,
         "Multi-tenant SaaS foundation with billing hooks.",
         ["Multi-tenant data model", "Auth and roles", "Subscription/billing hooks", "Admin dashboard", "Observability baseline", "Staging and production deploy"],
         ["SaaS MVP", "Admin tools", "Ops documentation"],
         "10-14 weeks", revisions="Three milestone reviews.", order=4),
    _pkg("mobile-apps", "mobile-app-mvp", "Mobile App MVP", 99900,
         "A cross-platform MVP for iOS and Android.",
         ["Core flows", "API integration", "Push notifications", "Crash/analytics", "Store submission pack"],
         ["Mobile app", "Store pack", "Backend integration"],
         "8-12 weeks", revisions="Two milestone reviews.", order=5),
    _pkg("api-development", "api-platform", "API Platform Build", 49900,
         "A secure documented API for your product.",
         ["REST API", "Authentication", "OpenAPI docs", "Automated tests", "Rate limiting"],
         ["API service", "Spec", "Integration guide"],
         "4-6 weeks", revisions="Two revision rounds.", order=6),
    _pkg("api", "api-integration-pack", "API Integration Pack", 34900,
         "One production integration between two systems.",
         ["One integration", "Field mapping", "Retries and error logging", "Webhook support", "Monitoring hooks"],
         ["Working integration", "Integration map", "Runbook"],
         "2-4 weeks", revisions="Two revision rounds.", order=7),
    _pkg("ai", "ai-assistant-build", "AI Assistant Build", 69900,
         "A scoped AI assistant grounded in your knowledge.",
         ["Knowledge ingestion", "Retrieval pipeline", "Guardrails", "Evaluation set", "Admin review UI"],
         ["AI assistant", "Evaluation report", "Ops guide"],
         "5-8 weeks", revisions="Two revision rounds.", order=8),
    _pkg("ai-automation", "automation-suite", "Business Automation Suite", 79900,
         "Three automated workflows with monitoring and retries.",
         ["Three workflows", "System integrations", "Approval gates", "Monitoring and retries", "Runbook and training"],
         ["Automated workflows", "Runbook", "Monitoring dashboard"],
         "5-8 weeks", revisions="Two revision rounds.", order=9),
    _pkg("ai-automation", "ai-workflow-pack", "AI Workflow Pack", 59900,
         "Two AI-assisted workflows with human review.",
         ["Two AI workflows", "Classification/drafting steps", "Human approval gates", "Logging", "Evaluation notes"],
         ["Automated workflows", "Runbook"],
         "3-6 weeks", revisions="Two revision rounds.", order=10),
    _pkg("bpm", "bpm-audit", "Process Automation Audit", 44900,
         "Process map, automation opportunities and a build plan.",
         ["Process mapping", "Automation opportunity scoring", "Data/integration review", "Build plan and estimate"],
         ["Audit report", "Automation roadmap"],
         "2-3 weeks", revisions="One review round.", order=11),
    _pkg("db-design", "database-design", "Database Design Package", 39900,
         "Schema, indexes, migrations and documentation.",
         ["Entity model", "Schema and indexes", "Migration scripts", "Query review", "Documentation"],
         ["Data model", "Migrations", "Docs"],
         "2-4 weeks", revisions="Two revision rounds.", order=12),
    _pkg("backend", "backend-platform", "Backend Platform Build", 89900,
         "A production-ready backend with auth, jobs and monitoring.",
         ["API service", "Auth and permissions", "Background jobs", "Logging/metrics", "Automated tests"],
         ["Backend service", "Docs", "Deployment guide"],
         "6-10 weeks", revisions="Three milestone reviews.", order=13),
    _pkg("systems-integration", "systems-integration", "Systems Integration Project", None,
         "Multi-system integration with reconciliation and monitoring.",
         ["Integration architecture", "Data mapping", "Sync/reconciliation", "Error monitoring", "Rollout plan"],
         ["Integration platform", "Architecture docs", "Monitoring"],
         "8-14 weeks", revisions="Agreed in proposal.", quote=True,
         pricing_note="Custom quotation after system audit.", order=14),
    _pkg("software", "software-discovery", "Custom Software Discovery", 99900,
         "Requirements, architecture and a working proof of concept.",
         ["Requirements workshops", "Architecture", "Data model", "Clickable prototype or proof of concept", "Delivery roadmap"],
         ["Discovery report", "Architecture", "Roadmap"],
         "3-4 weeks", revisions="One clarification round.", order=15),
    _pkg("software", "custom-software-build", "Custom Software Build", 499900,
         "A fixed-scope software build after discovery.",
         ["Agreed scope", "Milestone delivery", "Automated tests", "Deployment", "Documentation"],
         ["Working software", "Docs", "Runbook"],
         "6-12 weeks", revisions="Agreed in proposal.", order=16),
    _pkg("maintenance", "maintenance-retainer", "Technical Maintenance Retainer", 29900,
         "Monthly updates, monitoring and support hours.",
         ["Security/dependency updates", "Monitoring", "Up to 8 support hours", "Monthly report", "Backup checks"],
         ["Monthly report", "Support channel"],
         "Monthly", pricing_note="Billed monthly.", order=17),
    _pkg("consulting", "software-consulting", "Software Consulting Sprint", 19900,
         "An architecture and delivery review with recommendations.",
         ["Architecture review", "Delivery process review", "Risk register", "Prioritised recommendations"],
         ["Advisory report", "Roadmap"],
         "1-2 weeks", revisions="One clarification round.", order=18),
]

# ---------------------------------------------------------------------------
# Elevanta Consulting
# ---------------------------------------------------------------------------

ELEVANTA_SERVICES = [
    _svc("strategy", "Business Strategy Consulting", "Strategy",
         "Goals, choices and a plan.",
         "Strategy consulting to clarify direction, priorities and trade-offs through structured "
         "analysis, working sessions and a written plan.",
         ["Situation analysis", "Strategy workshop", "Prioritisation", "Roadmap", "Measurement framework"],
         ["Strategy document", "Roadmap", "Executive summary"],
         "2-4 weeks", ["Business goals", "Current performance data", "Leadership availability"],
         "Engagements are scoped in writing before work starts."),
    _svc("process", "Business Process Optimization", "Operations",
         "Simplify and measure operations.",
         "Process optimisation using mapping, waste analysis, redesign and measurement to reduce "
         "cycle time and rework.",
         ["Process mapping", "Bottleneck analysis", "Redesigned workflow", "Role clarity", "KPIs"],
         ["Process maps", "Optimisation plan", "KPI tracker"],
         "3-6 weeks", ["Process owner", "Access to teams/data", "Current SOPs if any"],
         "Implementation support is quoted separately unless included."),
    _svc("operations", "Operational Consulting", "Operations",
         "Day-to-day operating improvements.",
         "Operational consulting focused on capacity, quality, service levels and management "
         "rhythms for growing teams.",
         ["Operational review", "Capacity and quality analysis", "Management cadence", "Improvement backlog", "Monthly review"],
         ["Operating review", "Improvement plan", "Meeting cadence guide"],
         "4-week engagement or monthly", ["Operations data", "Team availability", "Current tools"],
         "Software licences are separate."),
    _svc("research", "Market Research", "Research",
         "Competitors, demand and positioning.",
         "Market research covering market size signals, competitor moves, customer needs and "
         "positioning opportunities using desk research and interviews.",
         ["Desk research", "Competitor mapping", "Customer interviews", "Opportunity assessment", "Recommendations"],
         ["Research brief/report", "Insight summary"],
         "2-4 weeks", ["Target market", "Known competitors", "Access to customers/team"],
         "Participant incentives and paid datasets are separate."),
    _svc("analysis", "Business Analysis", "Analysis",
         "Translate data and processes into decisions.",
         "Business analysis covering requirements, data flows, performance drivers and option "
         "appraisal with clear recommendations.",
         ["Data and process review", "Root-cause analysis", "Options appraisal", "Business case", "Recommendations"],
         ["Analysis report", "Decision brief"],
         "2-4 weeks", ["Available data", "Key stakeholders", "Decision context"],
         "Data access and quality remain the client's responsibility."),
    _svc("project-management", "Project Management Consulting", "Delivery",
         "Plan, govern and deliver important projects.",
         "Project management support including scope definition, planning, risk management, "
         "stakeholder reporting and delivery governance.",
         ["Project plan", "Risk/issue register", "Governance rhythm", "Stakeholder reporting", "Delivery review"],
         ["Project plan", "Weekly status reports", "Closeout review"],
         "4-12 weeks", ["Project objectives", "Sponsor availability", "Team/resource list"],
         "Tool licences and third-party costs are separate."),
    _svc("growth", "Growth Planning", "Strategy",
         "Prioritised growth roadmap.",
         "Growth planning connecting market opportunities, offer design, channels and capacity "
         "into a practical 6-12 month roadmap.",
         ["Growth diagnostic", "Opportunity sizing", "Channel/offer plan", "Capacity check", "Prioritised roadmap"],
         ["Growth plan", "KPI dashboard outline", "90-day priorities"],
         "2-4 weeks", ["Revenue data", "Sales/customer insight", "Leadership workshop"],
         "Revenue outcomes depend on execution and market conditions."),
    _svc("digital-transformation", "Digital Transformation Consulting", "Technology",
         "Modernise tools and workflows without disruption.",
         "Digital transformation advisory covering current-state assessment, target architecture, "
         "tool rationalisation, phased roadmap and change management.",
         ["Current-state assessment", "Process/tool inventory", "Target operating model", "Phased roadmap", "Change plan"],
         ["Transformation roadmap", "Assessment report", "Governance model"],
         "4-8 weeks", ["Process/system inventory", "IT and business stakeholders", "Budget constraints"],
         "Software and implementation costs are separate.", quote=True,
         price_note="Custom quotation after assessment."),
    _svc("workflow-improvement", "Workflow Improvement", "Operations",
         "Fix a specific slow or error-prone workflow.",
         "A focused engagement to map, redesign and pilot improvements for one priority workflow.",
         ["Workflow mapping", "Bottleneck analysis", "Redesigned steps", "RACI", "Pilot measurement"],
         ["Workflow map", "Redesign plan", "Pilot report"],
         "2-3 weeks", ["Selected workflow", "Process participants", "Existing metrics"],
         "Change management beyond the selected workflow is separate."),
    _svc("documentation", "Business Documentation", "Operations",
         "Clear SOPs, playbooks and process documents.",
         "Documentation of processes, roles and decisions into practical SOPs, playbooks and "
         "onboarding guides that teams actually use.",
         ["Process interviews", "SOP drafting", "Role/decision matrix", "Review cycle", "Template pack"],
         ["SOP pack", "Process map", "Onboarding guide"],
         "2-4 weeks", ["SME availability", "Existing documents", "Template preferences"],
         "One review round per document is included."),
    _svc("assessment", "Operational Assessment", "Operations",
         "An independent health check of core operations.",
         "A structured operational assessment covering capacity, process health, service levels, "
         "risk and improvement priorities.",
         ["Operational interviews", "Process/data review", "Risk assessment", "Benchmark scorecard", "Prioritised recommendations"],
         ["Assessment report", "Scorecard", "Improvement roadmap"],
         "2-3 weeks", ["Access to operational data", "Team interviews", "Service-level expectations"],
         "Recommendations are advisory; implementation is separate."),
    _svc("advisory", "Advisory Services", "Advisory",
         "Ongoing senior advisory support for leaders.",
         "A monthly advisory retainer for leadership questions, planning reviews, decision "
         "support and ad-hoc market/process input.",
         ["Monthly advisory session", "Async questions", "Document/plan review", "Decision memos", "Quarterly review"],
         ["Advisory notes", "Decision memos"],
         "Monthly", ["Named executive sponsor", "Access to relevant plans/data"],
         "Advisory sessions are online by default."),
]

ELEVANTA_PACKAGES = [
    _pkg("strategy", "strategy-session", "Strategy Session", 24900,
         "A focused working session with a written summary.",
         ["Half-day working session", "Pre-session brief review", "Facilitated decisions", "Written summary", "Next-step plan"],
         ["Session summary", "Action plan"],
         "1 week", revisions="One clarification round.", order=1),
    _pkg("strategy", "strategy-retainer", "Strategy Retainer", 89900,
         "Monthly strategic advisory and planning support.",
         ["Two working sessions per month", "Plan review", "Decision support", "KPI review", "Monthly summary"],
         ["Monthly advisory notes", "Decision memos"],
         "Monthly", pricing_note="Billed monthly.", order=2),
    _pkg("process", "process-optimization", "Process Optimisation Project", 59900,
         "Map, redesign and pilot one core process.",
         ["Process mapping", "Bottleneck analysis", "Redesigned workflow", "KPI definition", "Pilot measurement"],
         ["Process maps", "Redesign plan", "KPI tracker"],
         "3-5 weeks", revisions="Two review rounds.", order=3),
    _pkg("operations", "operations-audit", "Operations Audit", 74900,
         "Process review with prioritised recommendations.",
         ["Operational interviews", "Process/data review", "Risk review", "Scorecard", "Prioritised improvement roadmap"],
         ["Audit report", "Scorecard", "Roadmap"],
         "3-4 weeks", revisions="One review round.", order=4),
    _pkg("research", "research-brief", "Market Research Brief", 49900,
         "A compact market and competitor brief.",
         ["Desk research", "Competitor comparison", "Customer insight synthesis", "Opportunity notes", "Recommendations"],
         ["Research brief", "Insight summary"],
         "2-3 weeks", revisions="One review round.", order=5),
    _pkg("analysis", "business-analysis", "Business Analysis Engagement", 44900,
         "Analyse a decision, process or performance gap.",
         ["Data/process review", "Root-cause analysis", "Options appraisal", "Business case", "Decision brief"],
         ["Analysis report", "Decision brief"],
         "2-4 weeks", revisions="One review round.", order=6),
    _pkg("project-management", "project-management", "Project Management Support", 69900,
         "Part-time delivery leadership for one project.",
         ["Project plan", "Risk/issue register", "Weekly governance", "Status reporting", "Closeout review"],
         ["Project plan", "Weekly reports", "Closeout review"],
         "Monthly", pricing_note="Billed monthly.", order=7),
    _pkg("growth", "growth-plan", "Growth Plan", 54900,
         "A prioritised growth roadmap with KPIs.",
         ["Growth diagnostic", "Opportunity sizing", "Offer/channel plan", "Capacity check", "90-day and 12-month roadmap"],
         ["Growth plan", "KPI outline"],
         "3-4 weeks", revisions="One review round.", order=8),
    _pkg("digital-transformation", "digital-transformation", "Digital Transformation Assessment", None,
         "Assessment and phased roadmap for modernising operations.",
         ["Current-state assessment", "Tool/process inventory", "Target operating model", "Phased roadmap", "Change plan"],
         ["Assessment report", "Roadmap"],
         "4-8 weeks", revisions="Agreed in proposal.", quote=True,
         pricing_note="Custom quotation after assessment scoping.", order=9),
    _pkg("workflow-improvement", "workflow-improvement", "Workflow Improvement Sprint", 34900,
         "Redesign one slow workflow and pilot the fix.",
         ["Workflow mapping", "Bottleneck analysis", "Redesigned steps", "RACI", "Pilot measurement"],
         ["Workflow map", "Redesign plan", "Pilot report"],
         "2-3 weeks", revisions="Two review rounds.", order=10),
    _pkg("documentation", "documentation-pack", "Business Documentation Pack", 29900,
         "SOPs and process documentation for a team.",
         ["Process interviews", "Up to five SOPs", "Role/decision matrix", "Onboarding guide", "Review cycle"],
         ["SOP pack", "Process map"],
         "2-4 weeks", revisions="One review round per document.", order=11),
    _pkg("assessment", "operational-assessment", "Operational Assessment", 49900,
         "An independent operational health check.",
         ["Operational interviews", "Process/data review", "Risk assessment", "Benchmark scorecard", "Improvement roadmap"],
         ["Assessment report", "Scorecard"],
         "2-3 weeks", revisions="One review round.", order=12),
    _pkg("advisory", "advisory-retainer", "Advisory Retainer", 39900,
         "Monthly senior advisory support.",
         ["Monthly advisory session", "Async questions", "Document/plan review", "Decision memos"],
         ["Advisory notes", "Decision memos"],
         "Monthly", pricing_note="Billed monthly.", order=13),
    _pkg("strategy", "custom-engagement", "Custom Consulting Engagement", None,
         "A tailored multi-month consulting programme.",
         ["Custom scope", "Dedicated engagement lead", "Workshops", "Deliverables agreed in proposal", "Executive reviews"],
         ["Agreed deliverables", "Engagement report"],
         "Quoted per engagement", revisions="Agreed in proposal.", quote=True,
         pricing_note="Custom quotation after scoping call.", order=14),
]


DEMO_CATALOGUE: Dict[str, Dict[str, Any]] = {
    "webora-digital": {
        "name": "Webora Digital",
        "tagline": "Websites that turn visitors into customers.",
        "industry": "Web Development and Digital Marketing",
        "founded_year": 2018,
        "location": "Lahore, Pakistan",
        "location_status": "city_only",
        "website": None,
        "website_status": "not_provided",
        "support_email": None,
        "email_status": "not_provided",
        "support_phone": None,
        "phone_status": "not_provided",
        "owner_name": "Hassan Raza",
        "owner_role": "Founder & CEO",
        "owner_bio": (
            "Hassan Raza is the founder and CEO of Webora Digital. He "
            "started the studio in 2018 after a decade of building business websites "
            "and leads strategy, project scoping and quality review for client work."
        ),
        "description": (
            "Webora Digital is a web development and digital "
            "marketing agency established in 2018. It designs and builds business, "
            "corporate and e-commerce websites, custom web applications and landing "
            "pages, and supports clients with redesigns, maintenance, performance, "
            "SEO, content strategy, social media and advertising management."
        ),
        "about": (
            "Webora Digital partners with small and mid-sized businesses that need a "
            "website that is fast, easy to update and measured against real enquiries "
            "or sales. The 14-person team combines strategists, designers, "
            "developers and marketers. Projects start with a clear scope and finish "
            "with handover documentation and training, not a mystery black box."
        ),
        "mission": (
            "To give every growing business a professional, fast and measurable online "
            "presence without unnecessary complexity."
        ),
        "vision": (
            "To be the most trusted web partner for owner-led businesses "
            "that want practical growth rather than vanity websites."
        ),
        "services": WEBORA_SERVICES,
        "packages": WEBORA_PACKAGES,
        "policies": [
            _policy("policy", "Revision policy", "Website packages include two revision rounds unless a package states otherwise. Further changes are quoted separately."),
            _policy("policy", "Deposit and milestones", "Projects start with a 50% deposit; the remainder is due before launch. Custom builds are billed by agreed milestones."),
            _policy("policy", "Content and asset ownership", "On final payment the client owns the delivered website files and content. Third-party licences remain under their own terms."),
            _policy("policy", "Payments and gateway fees", "Webora does not process payments on your behalf. Payment gateway and hosting fees are paid directly to those providers."),
            _policy("terms", "Pricing notice", "All service descriptions and prices shown are indicative, not binding offers; a written quotation or order confirmation is required before work begins."),
            _faq("How long does a website take?", "Starter sites take about two weeks, business sites three to four weeks, corporate sites four to six weeks and e-commerce stores four to six weeks depending on catalogue and integrations."),
            _faq("What do you need from me before starting?", "Your business details, brand assets, content or copy draft, product data for a store, and access to an existing domain or hosting account if you have one."),
            _faq("Do you write content?", "Content structure and landing-page copy guidance are included in some packages. Full copywriting can be added or you can supply approved copy."),
            _faq("Can you fix my existing slow website?", "Yes. The Speed Optimisation Sprint audits Core Web Vitals and implements measured improvements such as image delivery, caching and script cleanup."),
            _faq("Do you provide hosting?", "Managed hosting is available as a monthly plan with SSL, backups and monitoring. You can also host on your own infrastructure."),
            _faq("Is the e-commerce checkout secure?", "We integrate established payment providers and follow secure configuration practices; Webora never stores full card details."),
        ],
        "testimonials": [
            _testimonial("Ayesha Siddiqui", "Owner, furniture store", "Clear scope and on time", "The Webora team explained every phase, delivered the store on the promised date and trained our staff on order management."),
            _testimonial("Bilal Ahmed", "Operations lead, logistics firm", "Website finally feels fast", "After the redesign our pages loaded noticeably faster and the enquiry form started routing properly to our sales inbox."),
            _testimonial("Sana Khan", "Founder, wellness brand", "Practical marketing help", "They did not just sell ads; they fixed the landing page and tracking first. The reporting was easy to understand."),
        ],
        "requirement_questions": [
            # Web development services
            _q(
                "website_type",
                "What type of website do you need?",
                "For example a business website, e-commerce store, landing page, web application or a redesign of an existing site.",
                placeholder="e.g. E-commerce store for a clothing brand",
                required=True,
                categories=["Web Development"],
            ),
            _q(
                "business_name",
                "Business or store name",
                "The name customers know your business by.",
                placeholder="e.g. Northstar Coffee Roasters",
                categories=["Web Development"],
            ),
            _q(
                "pages_or_products",
                "Pages or products at launch",
                "A rough count is fine; you can refine the details with the company later.",
                placeholder="e.g. 6 pages or 40 products",
                categories=["Web Development"],
            ),
            _q(
                "features",
                "Required features or functionality",
                "Mention any must-haves such as lead forms, a blog, online payments, shipping, customer accounts or integrations.",
                placeholder="e.g. Contact form, online ordering and payments",
                categories=["Web Development"],
            ),
            _q(
                "timeline",
                "Target deadline / launch date",
                "Share a target date, a timeframe (for example 'within 8 weeks'), or 'no fixed deadline yet'. An exact date is not required.",
                placeholder="e.g. Within 8 weeks / before summer / no fixed deadline yet",
                categories=["Web Development"],
            ),
            # Digital marketing services
            _q(
                "marketing_goal",
                "What do you want to achieve?",
                "For example more qualified leads, higher search rankings, more social enquiries or better campaign conversions.",
                placeholder="e.g. Increase qualified leads from Google search",
                required=True,
                categories=["Digital Marketing"],
            ),
            _q(
                "marketing_channels",
                "Current website and channels",
                "Share your website or social pages if they exist, and which channels you already use.",
                placeholder="e.g. WordPress site, Instagram and Google Ads already running",
                categories=["Digital Marketing"],
            ),
            _q(
                "audience_sector",
                "Target audience and market",
                "Who are you trying to reach, and where are they located?",
                placeholder="e.g. Small clinics in Karachi and Lahore",
                categories=["Digital Marketing"],
            ),
            _q(
                "marketing_assets",
                "Existing access and assets",
                "Mention accounts, analytics, brand assets or content you can provide; say if you need help setting them up.",
                placeholder="e.g. Analytics access and logo files; no ad account yet",
                categories=["Digital Marketing"],
            ),
            _q(
                "timeline",
                "Target deadline / launch date",
                "Share a target date, a timeframe (for example 'within 8 weeks'), or 'no fixed deadline yet'. An exact date is not required.",
                placeholder="e.g. Within 6 weeks / before Eid / no fixed deadline yet",
                categories=["Digital Marketing"],
            ),
        ],
    },
    "motionova-studios": {
        "name": "Motionova Studios",
        "tagline": "Motion that makes your story impossible to ignore.",
        "industry": "Animation and Creative Production",
        "founded_year": 2019,
        "location": "Karachi, Pakistan",
        "location_status": "city_only",
        "website": None,
        "website_status": "not_provided",
        "support_email": None,
        "email_status": "not_provided",
        "support_phone": None,
        "phone_status": "not_provided",
        "owner_name": "Zara Qureshi",
        "owner_role": "Founder & Creative Director",
        "owner_bio": (
            "Zara Qureshi is the founder and creative director of Motionova "
            "Studios. She founded the studio in 2019 after working as an animator and "
            "illustrator, and oversees creative direction, storyboarding and animation quality."
        ),
        "description": (
            "Motionova Studios is an animation and creative production studio "
            "established in 2019. It creates 2D and 3D animation, explainer videos, "
            "motion graphics, character design, product animation and visualisation, "
            "logo animation, promotional videos, storyboards, illustration and graphic design."
        ),
        "about": (
            "Motionova Studios is a creative production team of animators, "
            "illustrators, designers and editors. Every production starts with a clear "
            "creative brief and storyboard so animation style, duration, resolution and "
            "revision rounds are agreed before production begins. The studio works "
            "remotely with marketing teams, product companies and agencies."
        ),
        "mission": (
            "To turn complex ideas into clear, memorable motion that helps audiences "
            "understand and act."
        ),
        "vision": (
            "To be a creative studio known for disciplined production, "
            "honest timelines and animation that serves the message."
        ),
        "services": MOTIONOVA_SERVICES,
        "packages": MOTIONOVA_PACKAGES,
        "policies": [
            _policy("policy", "Revision policy", "Animation packages include two revision rounds unless stated otherwise; each extra round is billed per round."),
            _policy("policy", "Asset and file ownership", "Final approved deliverables transfer to the client on final payment. Working project files are included only where the package lists them."),
            _policy("policy", "Script and voice-over", "Scriptwriting and professional voice-over are optional add-ons unless explicitly included in the selected package."),
            _policy("policy", "Stock and music licensing", "Licensed stock footage, music and fonts are passed through at cost and remain subject to their licence terms."),
            _policy("terms", "Pricing notice", "All descriptions, durations and prices are indicative, not binding offers; final scope and pricing are confirmed in writing."),
            _faq("How long is the production timeline?", "Logo animations and motion packs take one to two weeks; explainers three to five weeks; 3D product work four to eight weeks depending on complexity."),
            _faq("Do you provide the script and voice-over?", "Script polish can be included in some explainer packages. Professional voice-over and full scriptwriting are add-ons."),
            _faq("What resolution and formats do I receive?", "Packages are delivered in 1080p or higher with platform-ready exports such as 16:9, 1:1 and 9:16 where listed."),
            _faq("Can you animate an existing product model?", "Yes if you supply CAD files, renders or detailed reference images. Model preparation is included where the package specifies it."),
            _faq("How many revisions are included?", "Most packages include two revision rounds; premium and 3D packages may include three. Extra rounds are quoted per round."),
            _faq("Do you work with raw footage?", "Yes. Video Editing packages cover assembly, colour correction, sound balance and captions for supplied footage."),
        ],
        "testimonials": [
            _testimonial("Hira Nadeem", "Marketing manager, app team", "Explainer nailed the story", "The storyboard made feedback easy, and the final 60-second explainer explained our product better than our own slide deck."),
            _testimonial("Omar Farooq", "Founder, hardware startup", "3D product render looked great", "Motionova turned our dimensions and photos into a clean product animation that we used across our launch page and ads."),
            _testimonial("Mariam Shah", "Brand lead, retailer", "Reliable creative partner", "Timelines were realistic and the revision process was clear. The motion graphics kit was easy for our team to reuse."),
        ],
        "requirement_questions": [
            # Animation services
            _q(
                "project_goal",
                "What story should the piece tell?",
                "Briefly describe the product, service or idea, and what viewers should understand or do after watching.",
                placeholder="e.g. 30-second explainer showing how our app works",
                required=True,
                categories=["Animation"],
            ),
            _q(
                "duration",
                "Target video length",
                "A rough length is fine, for example 15, 30 or 60 seconds.",
                placeholder="e.g. 30 seconds",
                categories=["Animation"],
            ),
            _q(
                "style",
                "Style and references",
                "Describe the visual style or tone and share any reference videos or brands.",
                placeholder="e.g. Clean 3D product shots, friendly and modern",
                categories=["Animation"],
            ),
            _q(
                "script_assets",
                "Script and assets ready?",
                "Tell us whether you have a script, storyboard and brand or product files, or need help creating them.",
                placeholder="e.g. Script ready; product photos available; no storyboard yet",
                categories=["Animation"],
            ),
            _q(
                "resolution_timeline",
                "Delivery format and target deadline / launch date",
                "What formats or aspect ratios do you need, and is there a target deadline, timeframe (for example 'within 4 weeks') or no fixed deadline yet? An exact date is not required.",
                placeholder="e.g. 16:9 and 9:16, within 4 weeks / no fixed deadline yet",
                categories=["Animation"],
            ),
            # Video services
            _q(
                "video_goal",
                "What is the video for?",
                "Describe the purpose, audience and key message of the video.",
                placeholder="e.g. Promo video for a product launch",
                required=True,
                categories=["Video"],
            ),
            _q(
                "footage_or_script",
                "Script, footage and assets",
                "Tell us what footage, script, storyboard or brand assets you already have and what is missing.",
                placeholder="e.g. Raw footage ready; need editing and captions",
                categories=["Video"],
            ),
            _q(
                "duration",
                "Target video length",
                "A rough length is fine, for example 30 or 60 seconds.",
                placeholder="e.g. 45 seconds",
                categories=["Video"],
            ),
            _q(
                "style",
                "Style and references",
                "Describe the tone, pacing or references you like.",
                placeholder="e.g. Upbeat, short cuts and bold captions",
                categories=["Video"],
            ),
            _q(
                "timeline",
                "Target deadline / launch date",
                "Share a target date, a timeframe (for example 'within 4 weeks'), or 'no fixed deadline yet'. An exact date is not required.",
                placeholder="e.g. Within 3 weeks / before launch day / no fixed deadline yet",
                categories=["Video"],
            ),
            # Design services
            _q(
                "design_goal",
                "What do you need designed?",
                "Describe the character, illustration or graphic and where it will be used.",
                placeholder="e.g. Mascot for a children's brand",
                required=True,
                categories=["Design"],
            ),
            _q(
                "style",
                "Style and references",
                "Describe the look, tone and colours you have in mind, and share reference brands or images.",
                placeholder="e.g. Bold flat illustration with teal and gold",
                categories=["Design"],
            ),
            _q(
                "usage_formats",
                "Size and delivery formats",
                "Where will the design appear (print, web, social or packaging) and in what sizes?",
                placeholder="e.g. Social posts and packaging labels, 1:1 and 4:5",
                categories=["Design"],
            ),
            _q(
                "existing_assets",
                "Existing brand assets",
                "Share any logos, colour codes, fonts or guidelines the design should follow.",
                placeholder="e.g. Logo and colour palette ready",
                categories=["Design"],
            ),
            _q(
                "timeline",
                "Target deadline / launch date",
                "Share a target date, a timeframe (for example 'within 2 weeks'), or 'no fixed deadline yet'. An exact date is not required.",
                placeholder="e.g. Within 2 weeks / no fixed deadline yet",
                categories=["Design"],
            ),
            # Creative advertising services
            _q(
                "campaign_goal",
                "Campaign objective",
                "What should the creative achieve?",
                placeholder="e.g. Launch a new service and increase sign-ups",
                required=True,
                categories=["Creative"],
            ),
            _q(
                "audience_offer",
                "Audience and offer",
                "Who is the creative aimed at, and what is the main offer or message?",
                placeholder="e.g. Young professionals; free first consultation",
                categories=["Creative"],
            ),
            _q(
                "delivery_formats",
                "Formats and channels",
                "Where will the creative run, and what sizes or durations do you need?",
                placeholder="e.g. Instagram Reels and YouTube pre-roll",
                categories=["Creative"],
            ),
            _q(
                "timeline",
                "Target deadline / launch date",
                "Share a target date, a timeframe, or 'no fixed deadline yet'. An exact date is not required.",
                placeholder="e.g. Within 3 weeks / no fixed deadline yet",
                categories=["Creative"],
            ),
        ],
    },
    "brandora-group": {
        "name": "Brandora Group",
        "tagline": "Brands built to grow and teams built to scale.",
        "industry": "Branding, Business Growth and Recruitment",
        "founded_year": 2020,
        "location": "Islamabad, Pakistan",
        "location_status": "city_only",
        "website": None,
        "website_status": "not_provided",
        "support_email": None,
        "email_status": "not_provided",
        "support_phone": None,
        "phone_status": "not_provided",
        "owner_name": "Daniyal Farooq",
        "owner_role": "Founder & Managing Partner",
        "owner_bio": (
            "Daniyal Farooq is the founder and managing partner of Brandora "
            "Group. He founded the firm in 2020 and advises founder-led businesses on "
            "brand positioning, growth planning and building their teams."
        ),
        "description": (
            "Brandora Group is a branding and business growth company "
            "established in 2020. It designs logos and complete brand identities, "
            "develops brand and marketing strategy, guides business positioning and "
            "growth, plans campaigns and supports recruitment campaigns."
        ),
        "about": (
            "Brandora Group is a consultancy combining brand strategists, "
            "designers and growth practitioners. It helps founder-led businesses make "
            "clear choices about who they serve and how they show up, then turns those "
            "choices into identity systems, messaging and practical marketing plans. "
            "Recruitment support helps growing teams communicate roles clearly and run "
            "fair, structured hiring processes."
        ),
        "mission": (
            "To help ambitious businesses build clear, consistent brands and the "
            "practical systems that grow them."
        ),
        "vision": (
            "To be a partner of choice for businesses that want strategy, "
            "identity and growth to work together."
        ),
        "services": BRANDORA_SERVICES,
        "packages": BRANDORA_PACKAGES,
        "policies": [
            _policy("policy", "Revision policy", "Logo Essentials includes two concept rounds; identity projects include three. Extra rounds are billed separately."),
            _policy("policy", "Ownership and final files", "On final payment the client owns the delivered logo files and brand guide. Concept directions not selected remain the studio's work."),
            _policy("policy", "Strategy and research scope", "Workshops are online unless agreed otherwise; travel and participant incentives are billed separately."),
            _policy("policy", "Recruitment boundaries", "Brandora supports hiring process and campaign work; final hiring decisions and employment terms remain with the client."),
            _policy("terms", "Pricing notice", "All services, packages and prices shown are indicative, not binding offers; a written quotation or order confirmation is required before work begins."),
            _faq("Who owns the final logo?", "On final payment the client owns the delivered logo files and brand guide."),
            _faq("How many logo concepts are included?", "Logo Essentials includes two concept directions and Logo Premium includes three. Further directions are quoted separately."),
            _faq("Can you work with our existing brand?", "Yes. Brand guidelines, positioning and campaign planning can build on an existing identity, or we can refresh it through an identity package."),
            _faq("Do you guarantee recruitment candidates?", "No. We improve role messaging, sourcing plans, screening and interview structure; hiring outcomes depend on the market and client decisions."),
            _faq("What do you need for brand strategy?", "Access to leadership, existing customer/market insight, your current offers and a clear decision timeline."),
            _faq("Do you produce marketing content?", "Content strategy and campaign planning are offered; ongoing content production and ad spend are separate."),
        ],
        "testimonials": [
            _testimonial("Fatima Zahra", "Founder, skincare label", "Identity feels like us", "Brandora asked better questions than any previous designer and delivered a complete identity kit our packaging partner could use immediately."),
            _testimonial("Usman Sheikh", "Director, services company", "Strategy gave us focus", "The positioning work helped us stop chasing every customer and focus on the segment that actually values our service."),
            _testimonial("Nida Ali", "HR lead, technology firm", "Hiring process improved", "The recruitment sprint gave us a clear scorecard, a stronger job advert and a structured interview process."),
        ],
        "requirement_questions": [
            # Branding services
            _q(
                "branding_objective",
                "What branding help do you need?",
                "For example a logo, complete brand identity, brand guidelines or launching an existing brand.",
                placeholder="e.g. Logo and basic brand guidelines for a new cafe",
                required=True,
                categories=["Branding"],
            ),
            _q(
                "existing_brand",
                "Existing brand status",
                "Do you already have a logo or brand guidelines, or are you starting from scratch?",
                placeholder="e.g. Starting from scratch / have a logo but no guidelines",
                categories=["Branding"],
            ),
            _q(
                "deliverables",
                "Deliverables you need",
                "For example logo files, a brand guide, templates or launch materials.",
                placeholder="e.g. Logo files, colour palette and social templates",
                categories=["Branding"],
            ),
            _q(
                "audience_sector",
                "Target audience and sector",
                "Who is your target audience, and what sector or market do you operate in?",
                placeholder="e.g. Local customers in the food and beverage sector",
                categories=["Branding"],
            ),
            _q(
                "timeline",
                "Target deadline / launch date",
                "Share a target date, a timeframe (for example 'within 4 weeks'), or 'no fixed deadline yet'. An exact date is not required.",
                placeholder="e.g. Before launch in June / within 4 weeks / no fixed deadline yet",
                categories=["Branding"],
            ),
            # Growth services (no branding questions)
            _q(
                "growth_objective",
                "What growth challenge should we address?",
                "Describe the main goal or bottleneck, for example finding customers, refining offers, planning campaigns or validating a market.",
                placeholder="e.g. Flat sales despite steady website traffic",
                required=True,
                categories=["Growth"],
            ),
            _q(
                "current_challenges",
                "What have you tried so far?",
                "Share what is working, what is not, and any data or research you can provide.",
                placeholder="e.g. Running ads without clear results; 12 months of sales data available",
                categories=["Growth"],
            ),
            _q(
                "growth_outputs",
                "Expected outputs",
                "For example a growth plan, pricing recommendations, market research report or campaign plan.",
                placeholder="e.g. 90-day growth roadmap with priorities",
                categories=["Growth"],
            ),
            _q(
                "audience_sector",
                "Target audience and market",
                "Who are your best current customers, and who do you want to reach?",
                placeholder="e.g. Current retail buyers; aiming to add wholesale clients",
                categories=["Growth"],
            ),
            _q(
                "timeline",
                "Target deadline / launch date",
                "Share a target date, a timeframe (for example 'within 8 weeks'), or 'no fixed deadline yet'. An exact date is not required.",
                placeholder="e.g. Within 8 weeks / next quarter / no fixed deadline yet",
                categories=["Growth"],
            ),
            # Recruitment services (no branding questions)
            _q(
                "recruitment_objective",
                "Which role or hiring need are you recruiting for?",
                "Share the role title, number of hires and whether it is a new or replacement position.",
                placeholder="e.g. Two sales representatives to join in Q1",
                required=True,
                categories=["Recruitment"],
            ),
            _q(
                "hiring_challenge",
                "Hiring process or challenge",
                "Describe where hiring is stuck, for example sourcing candidates, screening or interviewing.",
                placeholder="e.g. Few qualified applicants; no structured interview process",
                categories=["Recruitment"],
            ),
            _q(
                "support_needed",
                "Support you need",
                "For example a role scorecard, job advert, sourcing plan, screening workflow or interview kit.",
                placeholder="e.g. Job advert, candidate scorecard and interview questions",
                categories=["Recruitment"],
            ),
            _q(
                "role_location",
                "Location, work model and salary range",
                "Where will the role be based, is it onsite, hybrid or remote, and what is the salary range if known?",
                placeholder="e.g. Lahore, hybrid, PKR 150k-200k",
                categories=["Recruitment"],
            ),
            _q(
                "timeline",
                "Target deadline / hiring date",
                "Share a target start date, a timeframe (for example 'within 6 weeks') or 'no fixed deadline yet'. An exact date is not required.",
                placeholder="e.g. Within 6 weeks / flexible",
                categories=["Recruitment"],
            ),
        ],
    },
    "nexora-technologies": {
        "name": "Nexora Technologies",
        "tagline": "Software and automation for teams that outgrow spreadsheets.",
        "industry": "Software Engineering and Technology Solutions",
        "founded_year": 2021,
        "location": "Lahore, Pakistan",
        "location_status": "city_only",
        "website": None,
        "website_status": "not_provided",
        "support_email": None,
        "email_status": "not_provided",
        "support_phone": None,
        "phone_status": "not_provided",
        "owner_name": "Mehreen Aslam",
        "owner_role": "Founder & CEO",
        "owner_bio": (
            "Mehreen Aslam is the founder and CEO of Nexora Technologies. "
            "She founded the company in 2021 after leading software product teams and "
            "guides engineering standards, client discovery and responsible AI delivery."
        ),
        "description": (
            "Nexora Technologies is a software engineering and technology "
            "solutions company established in 2021. It builds custom software, SaaS, "
            "web and mobile applications, APIs, AI applications and automation, and "
            "provides database design, integrations, maintenance and software consulting."
        ),
        "about": (
            "Nexora Technologies is a product-engineering team that helps "
            "organisations replace manual spreadsheets and disconnected tools with "
            "reliable software. Engagements begin with discovery or a fixed-scope "
            "package, then move through milestones with testing, deployment automation "
            "and handover documentation. AI work is grounded in client data and keeps "
            "humans in control of important decisions."
        ),
        "mission": (
            "To deliver dependable software and automation that removes busywork and "
            "gives teams clear, trustworthy data."
        ),
        "vision": (
            "To be a technology partner for organisations that want "
            "practical engineering over hype."
        ),
        "services": NEXORA_SERVICES,
        "packages": NEXORA_PACKAGES,
        "policies": [
            _policy("policy", "Support window", "Delivered software includes 30 days of defect support unless a maintenance retainer is purchased; new features are quoted separately."),
            _policy("policy", "Change requests and scope", "Fixed-scope packages cover the listed deliverables. Projects requiring discovery or custom scope are quoted individually."),
            _policy("policy", "Infrastructure and licences", "Cloud hosting, third-party licences, API usage and AI model costs are paid by the client unless explicitly included."),
            _policy("policy", "Data and security", "Access is limited to named project accounts, secrets are stored securely and production credentials are never placed in chat or source code."),
            _policy("terms", "Pricing notice", "All services, package prices and timelines shown are indicative, not binding offers; final scope, pricing and timelines are confirmed in writing."),
            _faq("Do you integrate with existing tools?", "Yes, API integrations connect supported systems after a security review and agreed field mapping."),
            _faq("What is the difference between a fixed package and custom quotation?", "Fixed packages have listed scope and price. Custom builds, mobile apps, AI features and multi-system integrations start with discovery and receive a written quotation."),
            _faq("Who owns the source code?", "On final payment the client owns the delivered project source code unless a different agreement is signed."),
            _faq("How is AI kept reliable?", "AI features use your approved data, retrieval grounding, guardrails, evaluation sets and human review for sensitive actions."),
            _faq("What happens after launch?", "Every delivery includes 30 days of defect support and handover documentation. Ongoing updates can be added through a maintenance retainer."),
            _faq("Do you provide hosting?", "Deployment can be configured on your cloud/hosting account. Infrastructure costs remain separate."),
        ],
        "testimonials": [
            _testimonial("Dania Malik", "COO, distribution company", "Spreadsheets replaced", "Nexora mapped our order process and delivered a clean internal tool. Our team stopped re-entering the same data three times."),
            _testimonial("Talha Raza", "CTO, SaaS startup", "Solid engineering", "The team pushed back on unnecessary complexity, documented the architecture and left us with a codebase our developers could own."),
            _testimonial("Sara Iqbal", "Operations manager, clinic", "Automation saved hours", "The workflow automation reduced manual reminders and gave us a clear audit trail for every request."),
        ],
        "requirement_questions": [
            # Software, AI and maintenance services
            _q(
                "objective",
                "What problem should the software solve?",
                "Describe the business problem or opportunity in plain language.",
                placeholder="e.g. Replace spreadsheets for tracking customer orders",
                required=True,
                categories=["Software Engineering", "Software", "AI", "Support"],
            ),
            _q(
                "application_type",
                "Type of solution",
                "For example a web app, SaaS product, mobile app, API, AI feature, CRM, database or maintenance of an existing system.",
                placeholder="e.g. Internal web app for our operations team",
                categories=["Software Engineering", "Software", "AI", "Support"],
            ),
            _q(
                "core_features",
                "Core features and user roles",
                "What must the first release do, and who will use it?",
                placeholder="e.g. Admin dashboard, order tracking and three user roles",
                categories=["Software Engineering", "Software", "AI", "Support"],
            ),
            _q(
                "integrations",
                "Existing systems and integrations",
                "Which tools, APIs, databases or data sources should it connect to? Mention any hosting or security constraints.",
                placeholder="e.g. Xero accounting, existing MySQL database and AWS hosting",
                categories=["Software Engineering", "Software", "AI", "Support"],
            ),
            _q(
                "users_timeline",
                "Users and target deadline / launch date",
                "Roughly how many users will use it, and is there a target deadline, timeframe (for example 'within 3 months') or no fixed deadline yet? An exact date is not required.",
                placeholder="e.g. 25 staff, within 12 weeks / no fixed deadline yet",
                categories=["Software Engineering", "Software", "AI", "Support"],
            ),
            # Automation services
            _q(
                "automation_objective",
                "Which process should be automated?",
                "Describe the manual process or workflow you want to improve and the outcome you expect.",
                placeholder="e.g. Route new support emails to the right team automatically",
                required=True,
                categories=["Automation"],
            ),
            _q(
                "current_process",
                "How does the process work today?",
                "List the steps, systems and people involved, and what happens at each hand-off.",
                placeholder="e.g. Form entries copied into a spreadsheet and emailed manually",
                categories=["Automation"],
            ),
            _q(
                "integrations",
                "Systems and data involved",
                "Which tools, APIs or documents must connect, and do you have sandbox or test access?",
                placeholder="e.g. Google Forms, Gmail and HubSpot; test accounts available",
                categories=["Automation"],
            ),
            _q(
                "volume_constraints",
                "Volume, controls and constraints",
                "Roughly how many requests per day or month, and are there approval or privacy rules to respect?",
                placeholder="e.g. About 150 requests a day; manager approval required",
                categories=["Automation"],
            ),
            _q(
                "timeline",
                "Target deadline / launch date",
                "Share a target date, a timeframe (for example 'within 6 weeks'), or 'no fixed deadline yet'. An exact date is not required.",
                placeholder="e.g. Within 6 weeks / no fixed deadline yet",
                categories=["Automation"],
            ),
            # Software consulting / advisory services (no branding questions)
            _q(
                "consulting_objective",
                "What decision or challenge do you need advice on?",
                "Describe the software challenge, for example architecture, delivery risk, scaling, security or choosing a direction.",
                placeholder="e.g. Review our architecture before a major scale-up",
                required=True,
                categories=["Advisory"],
            ),
            _q(
                "current_context",
                "Current setup and constraints",
                "Share your stack, team size, deadlines and any constraints the review should consider.",
                placeholder="e.g. Django/PostgreSQL app, four developers, launch in three months",
                categories=["Advisory"],
            ),
            _q(
                "expected_outcomes",
                "Expected outcomes",
                "What should the engagement leave you with, for example a review report, roadmap or hands-on guidance?",
                placeholder="e.g. Prioritised architecture roadmap and risk list",
                categories=["Advisory"],
            ),
            _q(
                "timeline",
                "Target deadline / engagement timeframe",
                "Share a target date, a timeframe (for example 'over the next 4 weeks') or 'no fixed deadline yet'. An exact date is not required.",
                placeholder="e.g. Next 4 weeks / flexible",
                categories=["Advisory"],
            ),
        ],
    },
    "elevanta-consulting": {
        "name": "Elevanta Consulting",
        "tagline": "Clear strategy, measurable operations.",
        "industry": "Business and Operations Consulting",
        "founded_year": 2022,
        "location": "Karachi, Pakistan",
        "location_status": "city_only",
        "website": None,
        "website_status": "not_provided",
        "support_email": None,
        "email_status": "not_provided",
        "support_phone": None,
        "phone_status": "not_provided",
        "owner_name": "Usman Tariq",
        "owner_role": "Founder & CEO",
        "owner_bio": (
            "Usman Tariq is the founder and principal consultant of Elevanta "
            "Consulting. He founded the firm in 2022 after years of operations and "
            "strategy advisory work, and leads client engagements and recommendations."
        ),
        "description": (
            "Elevanta Consulting is a business and operations consulting firm "
            "established in 2022. It supports leaders with business strategy, process "
            "optimisation, operational consulting, market research, business analysis, "
            "project management, growth planning, digital transformation advisory, "
            "workflow improvement, documentation, operational assessment and advisory services."
        ),
        "about": (
            "Elevanta Consulting is an advisory firm working with growing "
            "organisations that need clearer priorities and smoother operations. "
            "Engagements are practical and time-boxed: understand the current state, "
            "agree the decision or process change, and leave the client with written "
            "recommendations, owners and measures. Consulting is delivered online or "
            "on-site by prior arrangement."
        ),
        "mission": (
            "To help leadership teams make clearer decisions and build operations "
            "that scale without chaos."
        ),
        "vision": (
            "To be a trusted consulting partner for organisations "
            "navigating growth and operational change."
        ),
        "services": ELEVANTA_SERVICES,
        "packages": ELEVANTA_PACKAGES,
        "policies": [
            _policy("policy", "Engagement terms", "Consulting engagements are scoped in writing before work starts, including deliverables, timeline and review rounds."),
            _policy("policy", "Confidentiality", "Client information is used only for the engagement and is not shared with other clients or companies."),
            _policy("policy", "Scheduling and cancellation", "Sessions can be rescheduled with reasonable notice; missed sessions without notice may be counted against the engagement."),
            _policy("policy", "Advisory nature", "Consulting recommendations are advisory. Implementation, software licences and third-party costs are separate unless explicitly included."),
            _policy("terms", "Pricing notice", "All services, packages and prices shown are indicative, not binding offers; a written quotation or order confirmation is required before work begins."),
            _faq("How do sessions work?", "Sessions run online or on-site, with a written summary and next steps after each working session."),
            _faq("How long are engagements?", "Strategy sessions take about a week including preparation and summary; assessments and process projects typically run two to six weeks; retainers are monthly."),
            _faq("What should we prepare before an audit?", "Share current process documentation, performance data, team structure and the names of people who can explain how work really happens."),
            _faq("Do you implement recommendations?", "We can support implementation through project management or workflow improvement packages; advisory reports alone do not include implementation."),
            _faq("Can engagements be customised?", "Yes. Multi-team or multi-month programmes are quoted after a scoping call."),
            _faq("Do you guarantee financial results?", "No. We provide structured analysis, advice and measurable plans; outcomes depend on execution and market conditions."),
        ],
        "testimonials": [
            _testimonial("Hassan Raza", "Managing director, trading company", "Audit found the real bottleneck", "Elevanta interviewed our team honestly, mapped the order process and gave us a short list of changes that actually mattered."),
            _testimonial("Areeba Khan", "Founder, education service", "Growth plan was practical", "The roadmap prioritised what we could do with our small team instead of giving us a fifty-page wish list."),
            _testimonial("Imran Qureshi", "Head of operations, logistics firm", "Clear documentation", "Our SOPs are now easy to follow and new staff onboard faster because the documents match how the work is actually done."),
        ],
        "requirement_questions": [
            # Strategy and advisory services
            _q(
                "challenge",
                "What business challenge or decision do you need help with?",
                "Describe the situation and what a good outcome looks like.",
                placeholder="e.g. Decide whether to open a second branch this year",
                required=True,
                categories=["Strategy", "Advisory"],
            ),
            _q(
                "company_context",
                "Company size and context",
                "Share your industry, team size and current operating context.",
                placeholder="e.g. 25 staff, retail and online sales, growing steadily",
                categories=["Strategy", "Advisory"],
            ),
            _q(
                "objectives",
                "Expected outcomes or decisions",
                "What should the engagement deliver, for example a decision, written recommendations or an action plan?",
                placeholder="e.g. Written recommendation and 90-day action plan",
                categories=["Strategy", "Advisory"],
            ),
            _q(
                "engagement_timeline",
                "Engagement type and target deadline / launch date",
                "Do you need a short consultation, a fixed project or an ongoing retainer, and is there a target date, timeframe or no fixed deadline yet? An exact date is not required.",
                placeholder="e.g. Short project, within 6 weeks / flexible",
                categories=["Strategy", "Advisory"],
            ),
            # Operations, technology and delivery services
            _q(
                "challenge",
                "Which process or operational challenge should we improve?",
                "Describe the workflow, team or issue you want to fix and the outcome you expect.",
                placeholder="e.g. Order hand-off between sales and operations is slow",
                required=True,
                categories=["Operations", "Technology", "Delivery"],
            ),
            _q(
                "company_context",
                "Company size and context",
                "Share your industry, team size and current operating context.",
                placeholder="e.g. 40 staff, distribution business, three warehouses",
                categories=["Operations", "Technology", "Delivery"],
            ),
            _q(
                "current_process",
                "Current process, tools or systems",
                "Briefly describe how things work today and any data, SOPs or systems involved.",
                placeholder="e.g. Orders tracked in spreadsheets; no written SOPs",
                categories=["Operations", "Technology", "Delivery"],
            ),
            _q(
                "objectives",
                "Expected outcomes",
                "What should improve, for example shorter cycle time, clearer SOPs or fewer errors?",
                placeholder="e.g. Clear SOPs and a faster order hand-off",
                categories=["Operations", "Technology", "Delivery"],
            ),
            _q(
                "engagement_timeline",
                "Engagement type and target deadline / launch date",
                "Do you need a short consultation, a fixed project or an ongoing retainer, and is there a target date, timeframe or no fixed deadline yet? An exact date is not required.",
                placeholder="e.g. Fixed project, within 8 weeks / flexible",
                categories=["Operations", "Technology", "Delivery"],
            ),
            # Research and analysis services
            _q(
                "challenge",
                "What question or decision should the research answer?",
                "Describe the market, customer or business question you need clearer evidence on.",
                placeholder="e.g. Is there demand for our service in a new city?",
                required=True,
                categories=["Research", "Analysis"],
            ),
            _q(
                "company_context",
                "Company size and context",
                "Share your industry, team size and current operating context.",
                placeholder="e.g. 15 staff, education services, considering expansion",
                categories=["Research", "Analysis"],
            ),
            _q(
                "data_and_access",
                "Data, access and constraints",
                "What existing data, customers, competitors or documents can be shared, and are there any limitations?",
                placeholder="e.g. Two years of sales data; can interview eight customers",
                categories=["Research", "Analysis"],
            ),
            _q(
                "objectives",
                "Expected outcomes",
                "What format or decision should the analysis support?",
                placeholder="e.g. Short market report with a go/no-go recommendation",
                categories=["Research", "Analysis"],
            ),
            _q(
                "engagement_timeline",
                "Engagement type and target deadline / launch date",
                "Do you need a short consultation, a fixed project or an ongoing retainer, and is there a target date, timeframe or no fixed deadline yet? An exact date is not required.",
                placeholder="e.g. Fixed project, within 5 weeks / flexible",
                categories=["Research", "Analysis"],
            ),
        ],
    },
}


def load_company_spec(slug: str) -> Dict[str, Any]:
    return DEMO_CATALOGUE[slug]
