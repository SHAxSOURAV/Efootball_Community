import os

LEGAL_DEFAULT_VERSION = "2.0.0"
LEGAL_DEFAULT_EFFECTIVE_DATE = "2026-12-14T00:00:00Z"


def get_legal_contact_email() -> str:
    return (
        os.environ.get("FROM_EMAIL")
        or os.environ.get("SMTP_MAIL")
        or "support@example.com"
    )


def build_default_privacy_policy(contact: str) -> str:
    return (
        "## 1. Scope & Operator\n"
        "This Privacy Policy explains how **ECommunity** (`com.efootball.community`), operated and developed by **Sadim Hasan** (formerly branded as Efootball Community), collects, uses, stores, protects, and deletes personal data across our mobile application, web dashboard, and public web endpoints.\n"
        f"- **Developer & Copyright Owner**: Sadim Hasan\n"
        f"- **Application / Package ID**: ECommunity (`com.efootball.community`)\n"
        f"- **Contact**: For privacy requests, app ownership verification, or legal notices, email [{contact}](mailto:{contact}).\n\n"
        "## 2. Information We Collect\n"
        "- **Account & Profile Data**: Full name (up to 24 characters), email address, canonical email alias check (to prevent duplicate reward farming), bcrypt-hashed password, optional Google OAuth identifier, profile avatar, gameplan image, play style, favorite player/formation, and optional profile details (phone number, gender, date of birth).\n"
        "- **User-Generated & Community Content**: Home feed posts, tags, comments, likes, live match room codes, follower/block lists, 1-on-1 chat messages, lifetime trader reviews, and guided feedback submissions (public or private) including at most one optional screenshot attachment.\n"
        "- **Buy & Sell Marketplace & Trade Chat**: Account listing details, gameplan images, link-type flags (Konami ID, Google Play, Game Center, G-Lost), COIN offers, escrow delivery/confirmation timestamps, dispute reasons, and immutable trade chat logs (shared with platform administrators if `@admin` is mentioned or a dispute is opened).\n"
        "- **Wallet, Top-Up & Withdrawal Records**: bKash sender/receiver phone numbers, bKash Transaction IDs (`TrxID`), COIN and Sparks ledger entries, top-up/withdrawal statuses, giveaway entries/claims (submitted eFootball IDs), daily bonus streak states, and referral relationships.\n"
        "- **Device, Security & Anti-Fraud Telemetry**: Device identifiers (`deviceId`), IP addresses, browser/app User-Agent strings, active JWT session records, app version, operating system platform, and rate-limit/ban flags used strictly for security, Sybil/collusion prevention, and abuse mitigation.\n\n"
        "## 3. Public vs. Private Information Boundaries\n"
        "- **Public Surfaces**: Your name, avatar, game stats, public posts, comments, active match rooms, marketplace listings, trade reviews, winner badges, and **Public Feedback** submissions (including vote counts) are visible to other platform users. **Your private email address is never exposed on public posts, marketplace listings, or Public Feedback.**\n"
        "- **Private Surfaces**: **Private Feedback**, private account details, bKash `TrxID` submissions, 1-on-1 chats, non-escalated trade chats, and audit records are restricted to authorized participants and platform administrators.\n\n"
        "## 4. How We Use Your Data\n"
        "- Operate authentication (OTP verification, password resets, Google Sign-In, session revocation) and enforce mandatory policy re-consent logs.\n"
        "- Execute atomic COIN escrow holds, 10-hour auto-releases, bKash top-up/withdrawal reviews, giveaways, daily bonuses, and promotional Sparks rewards.\n"
        "- Detect and prevent multi-account farming, disposable/temporary email abuse (via domain blocklists and DNS MX checks), duplicate `TrxID` submissions, same-device/IP collusion, and marketplace scams.\n"
        "- Deliver real-time WebSocket updates, transactional emails, and offline push notifications.\n\n"
        "## 5. Third-Party Infrastructure & SDK Partners\n"
        "- **MongoDB Atlas & Redis**: Primary encrypted database storage and time-bounded (TTL) in-memory caching, distributed locks, presence tracking, and token/ban revocation.\n"
        "- **Cloudinary & AWS S3**: Hosted image/media storage and signed direct uploads with automated lifecycle cleanup.\n"
        "- **OneSignal**: Mobile push notifications routed using non-email external user identifiers when your device sockets are offline.\n"
        "- **Google Sign-In / OAuth**: Optional federated authentication if enabled in your app build.\n"
        "- **Typesense & Sentry**: Marketplace search indexing and application crash/performance telemetry with PII scrubbing enabled.\n"
        "- **SMTP Email & Configured Payment Providers**: Transactional OTP, account notice, giveaway winner emails, and supported billing/checkout processing.\n\n"
        "## 6. Data Retention & Automatic Deletion\n"
        "- **Account Deletion Grace Window**: Deleting your account via **Profile -> Account -> Delete Account** (`DELETE /api/v1/auth/me`) immediately logs you out and starts a **30-day soft-delete window**, after which your auth credentials, user profile, and profile images are permanently purged.\n"
        "- **Automated TTL & Media Cleanup**: In-app and admin notifications auto-expire after **30 days**. Temporary media expires in **2 days**, exports in **7 days**, chat attachments in **180 days**, and compliance media in **365 days**.\n"
        "- **Immutable Compliance Records**: Financial ledgers, escrow dispute transcripts, `UserConsentLog` acceptances, coin bans, and security audit logs may be retained as necessary for fraud prevention, chargeback defense, dispute resolution, and statutory compliance.\n\n"
        "## 7. Children's Privacy & Policy Updates\n"
        "- **Age Requirement**: Efootball Community is intended for users aged **18 years or older** (or the age of majority in your jurisdiction, unless acting with verified guardian consent). We do not knowingly collect data from children under 13.\n"
        "- **Policy Changes**: Material updates to this Privacy Policy may trigger an in-app mandatory re-consent prompt before continued use."
    )


def build_default_terms_and_conditions(contact: str) -> str:
    return (
        "## 1. Acceptance & Binding Agreement\n"
        "By registering for, accessing, or using **Efootball Community** (mobile app, admin dashboard, or web services), you agree to be legally bound by these Terms & Conditions and our Privacy Policy. If you do not agree, stop using the Platform immediately.\n"
        "- **Eligibility**: You confirm that you are at least **18 years old** (or have legal guardian consent in your jurisdiction) and are not subject to an active account or device ban.\n\n"
        "## 2. Independent Community Platform & No Affiliation\n"
        "**Efootball Community is an independent community and utility platform.** We are **NOT affiliated with, endorsed by, sponsored by, authorized by, or connected to Konami Digital Entertainment Co., Ltd., eFootball™, Google LLC, Apple Inc., bKash Limited, or any game publisher**. All third-party game names, logos, and trademarks remain the exclusive property of their respective owners.\n\n"
        "## 3. Account Security, Anti-Sybil & Fair-Play Rules\n"
        "- You are solely responsible for safeguarding your login credentials, OTP codes, and device sessions. Display names are strictly plain-text (max 24 characters) and may not impersonate staff or other players.\n"
        "- Multi-account farming, disposable/temporary emails, fake Gmail-dot/plus aliasing for bonus exploitation, bots, and same-device/IP reward collusion are strictly prohibited.\n\n"
        "## 4. Buy & Sell Marketplace & Peer-to-Peer Coin Escrow\n"
        "- **Neutral Technical Venue Only**: Efootball Community provides a listing board, immutable chat room, and timed COIN escrow workflow. **The Platform does NOT own, inspect, verify, warrant, or transfer any Konami ID, Google Play, Game Center, G-Lost, or eFootball account.** Users acknowledge that trading game accounts carries inherent risks under game publisher terms, and **Efootball Community makes NO guarantee that any sold account will remain accessible or unbanned**.\n"
        "- **Offers & Fixed-Price Gate**: All trade offers must be COIN multiples of 10. Listing access moves automatically to `IN_ESCROW` once a buyer accepts an offer, holding the agreed COIN in escrow.\n"
        "- **Immutable Chat & `@admin` Review**: Trade chat messages cannot be deleted. Mentioning `@admin` or opening a dispute grants administrators read access to **full past and future chat logs** for investigation.\n"
        "- **10-Hour Auto-Release & Finality**: After a seller marks an account delivered, the buyer has **10 hours** to verify login/ownership and either confirm release or open a dispute. **If the buyer does not respond or dispute within 10 hours, escrowed COIN releases automatically to the seller and cannot be reversed by the Platform.**\n"
        "- **Evidence & Dispute Decisions**: Users are advised to keep unedited screen recordings showing receipt, login, and verification. Admin dispute outcomes (`FULL_SELLER`, `FULL_BUYER`, percentage `SPLIT_RESOLVED`, or discretionary goodwill adjustment) are **final and binding**. **By using Buy & Sell, you expressly waive and release any legal claim against Efootball Community and its operators for seller/buyer fraud, post-release account pull-backs, publisher bans, or off-platform deals.**\n\n"
        "## 5. Virtual Economy (`COIN` & `Sparks`), Top-Ups & Withdrawals\n"
        "- **Closed-Loop Digital Units (Not Legal Tender or Banking)**: `COIN` and `Sparks` (`1 COIN = 1 BDT` reference metric; `1 COIN = 10 Sparks` utility ratio) are non-interest-bearing digital platform utility units. They are **NOT legal tender, bank deposits, securities, stored-value e-money, or regulated financial instruments**, and confer no property rights outside the Platform.\n"
        "- **Manual bKash Top-Ups**: Top-ups require an accurate sender number and valid unique `TrxID` (max 3 pending requests; 72-hour automatic expiry). We are not responsible for external mobile-banking outages, wrong recipient numbers entered by users, or third-party carrier reversals.\n"
        "- **Withdrawals**: COIN withdrawals are subject to admin review, minimum/maximum limits, stated percentage fees (`withdrawFeePercent`), and fraud checks.\n"
        "- **Shortfall Freeze & Coin Bans**: Approved top-up reversals/chargebacks or clawed-back rewards resulting in a negative balance automatically **freeze your wallet (`isFrozen`)** and may trigger a temporary or permanent account/device `CoinBan` without compensation.\n\n"
        "## 6. Giveaways, Daily Bonus, Referrals & Promotional Sparks\n"
        "- **Giveaways & 72-Hour Forfeiture**: Giveaway draws use cryptographically secure random selection (`CSPRNG`). Winners must submit valid claim details within **72 hours** or their prize is automatically **forfeited**. Admins may revoke and redraw prizes for rule violations.\n"
        "- **No Store Sponsorship**: **Apple Inc. and Google LLC are NOT sponsors of, nor involved in, any giveaway, contest, reward, or promotion inside this app.**\n"
        "- **Program Changes & Clawbacks**: Promotional Sparks (`Home Posts`, `Likes`, `Comments`, `Referrals`, `Daily Bonus`) may be adjusted, paused via kill-switch, or revoked/clawed back anytime if farming, collusion, or deleted content is detected.\n\n"
        "## 7. User Content, Public Feedback & Moderation\n"
        "- You remain solely responsible for content you post (posts, comments, rooms, reviews, photos, feedback). You grant us a worldwide, royalty-free, non-exclusive license to host, display, and moderate public content. Public Feedback omits your email; Admins may move public feedback to private or remove abusive content.\n"
        "- Reporting abusive posts or violating community rules may result in content removal, promo clawback, or immediate account suspension.\n\n"
        "## 8. Suspension, Termination & App Updates\n"
        "- We reserve the right to restrict features, mandate app updates (`forceUpdate`), suspend, or terminate your account at our sole discretion for security, fraud, chargebacks, or Terms violations, with **zero liability** for forfeited promotional credits, unconfirmed entries, or suspended access.\n\n"
        "## 9. Disclaimer of Warranties (`AS IS`)\n"
        "**THE PLATFORM, ESCROW TOOLS, SEARCH, NOTIFICATIONS, AND SERVICES ARE PROVIDED STRICTLY \"AS IS\" AND \"AS AVAILABLE\" WITHOUT WARRANTIES OF ANY KIND**, whether express, implied, or statutory, including implied warranties of title, non-infringement, merchantability, accuracy, security, or uninterrupted availability.\n\n"
        "## 10. Limitation of Liability\n"
        "**TO THE MAXIMUM EXTENT PERMITTED BY APPLICABLE LAW, EFOOTBALL COMMUNITY AND ITS OWNERS, DEVELOPERS, AND MODERATORS SHALL NOT BE LIABLE FOR ANY INDIRECT, INCIDENTAL, SPECIAL, CONSEQUENTIAL, OR PUNITIVE DAMAGES**, including loss of game accounts, digital currency/items, profits, goodwill, or data, whether in contract, tort, negligence, or strict liability. **IN NO EVENT SHALL OUR TOTAL AGGREGATE LIABILITY EXCEED THE NET PLATFORM SERVICE FEES (IF ANY) PAID BY YOU DIRECTLY TO US IN THE THREE (3) MONTHS PRECEDING THE CLAIM (OR ZERO FOR FREE USAGE).**\n\n"
        "## 11. Indemnification\n"
        "You agree to indemnify, defend, and hold harmless **Efootball Community** and its operators from any third-party claims, regulatory inquiries, losses, damages, or legal fees arising from: (a) your user content or feedback; (b) your Buy & Sell listings, deliveries, or disputes; (c) your breach of these Terms; or (d) your violation of Konami, Google, Apple, or financial provider rules.\n\n"
        "## 12. Pre-Suit Notice, Governing Law & Severability\n"
        "- **Mandatory 30-Day Informal Resolution**: Before bringing any legal claim or court filing, you must send a detailed written notice to "
        f"[{contact}](mailto:{contact}) and allow **30 calendar days** for good-faith informal resolution.\n"
        "- **Limitation Period**: To the extent permitted by law, any claim must be commenced within **six (6) months** after the claim accrues or be permanently barred.\n"
        "- **Governing Law & Severability**: These Terms are governed by the **laws of Bangladesh**. If any provision is held invalid or unenforceable, the remaining provisions shall continue in full force and effect."
    )
