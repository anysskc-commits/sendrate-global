# Published provider rate sources

Checked 29 Dec 2026; Eastern Exchange, Musandam Exchange and BIIECO added 30 Dec 2026; Lotus Remit and SBI Cosmoney added 31 Dec 2026. The Gulf → Nepal sources and their exclusions are listed in [GULF_SOURCES.md](GULF_SOURCES.md).
`scripts/fetch_published_rates.py` updates `web/data/published-rates.json`. It is scheduled every 30 minutes, but scheduled GitHub runs can be delayed or skipped, so the site shows when the rates were actually last updated (`generatedAt`). The board says "Rates refresh about every 30 minutes" only while that saved time is no more than 90 minutes old; after that it says the refresh is overdue.

Refresh schedule: GitHub Actions runs the refresh at minutes 7 and 37 of every hour (`7,37 * * * *`), with a 12-minute timeout and a concurrency group so runs do not overlap.
Source exception: the open ExchangeRate-API endpoint (open.er-api.com), used as the market reference, updates once a day and asks clients to request it at most once per hour. When the saved ExchangeRate-API reference is less than 60 minutes old, the next run reuses it instead of requesting it again, so that source is contacted at most hourly. Provider pages are checked on each refresh run. Lotus Remit declares Crawl-delay: 1 in robots.txt and is requested once per 30-minute refresh; no crawl-delay was found for the other included sources.

## Rules

- Only rates and fees the provider publishes on its own site or public calculator.
- robots.txt is checked before every request. Sites whose terms restrict reuse are excluded.
- No partner-only providers and no paid APIs. A comparison site is used only when its written terms allow republishing;
  each rate then names it, links to it and keeps its capture time.
- Each rate must be within 5% of a reference: Nepal Rastra Bank for NPR, otherwise ExchangeRate-API
  (Frankfurter, then Bank of Canada, as fallbacks). Rates quoted in the reverse direction are dropped, not inverted.
- Fees are never estimated. Ranges and "from" prices are shown as information only and are not ranked.
- Payout after fees = (send amount − fee) × rate, so every provider is compared on the same total spend.

## Included sources

| From | Provider | Rate source | Fee source |
|---|---|---|---|
| Qatar, UAE, Kuwait, Oman, Bahrain | The 16 Gulf sources in GULF_SOURCES.md | Same pages, now read for every destination currency | See Gulf fees below |
| Japan | DCOM Money Express | https://sendmoney.co.jp/en/fx-rate | https://sendmoney.co.jp/en/fee-rate (bands per destination) |
| Japan | Speed Money Transfer Japan | https://www.smtj.co.jp/ | https://www.smtj.co.jp/services/remittance-fee/ (bands per destination) |
| Japan | IME Remit | https://imeremit.com.np/exchange-rate/ (JPY → NPR; currently outside the 5% check) | https://imeremit.com.np/service-charge/ (range, information only) |
| South Korea | CROSS | https://www.crossenf.com/en/remittance/{nepal,philippines,thailand,vietnam} | Same pages (flat fee per transfer) |
| UK | Express Links | https://www.expresslinksintl.com/ calculator (app.expresslinksintl.com/api/SendMoney) | Same calculator response |
| UK | SpeedFast | https://speedfast.co.uk/ calculator | Not published |
| UK | UnityLink | https://unitylink.com/ calculator | Calculator fee sampled at 100, 500 and 1,000 GBP; verified only at those amounts |
| Australia | Sydney Forex | https://www.sydneyforex.com.au/ (standard account-deposit rate; promotion ignored) | https://www.sydneyforex.com.au/terms.aspx cross-checked with /m/ServiceandCharges.aspx |
| Australia | Kangaroo Service | https://www.kangaroo-service.com/au/countries calculator (helix-api.kangaroo-service.com) | https://www.kangaroo-service.com/au/faq flat fee, used only when the calculator agrees |
| US | Félix | https://www.felixpago.com/en calculator (fx-engine.prod.fpago.com/v1/public/rates, standard rate) | Bank-deposit fees in the same page's calculator configuration |
| Qatar | Eastern Exchange | https://easternexchange.com.qa/ homepage "Today's Rate" slider (per 1.00 QAR; matches the Remittance column on /todays-rate/) | Not published |
| Oman | Musandam Exchange | https://www.musandamexchange.om/ "Direct Bank Credit Rate" dropdown; the page loads each rate from /remittance/{id} on the same site | Not published |
| Bahrain | BIIECO | https://biieco.com/ "Latest Remittance Rate" table, "Credit to Account" column (per BHD) | Not published |
| Malaysia | Lotus Remit | https://www.lotusremit.com/transaction-fees schema.org ExchangeRateSpecification blocks (per MYR) | Same page schema.org Service offers (10 MYR for Nepal; Pakistan free above RM850) |
| South Korea | SBI Cosmoney | https://www.sbicosmoney.com/?lang=en homepage calculator payload (cp1000Amount / 1000, with lockId timestamp) | Same payload FEE_OUT bank-transfer fees (5,000 KRW for Nepal) |

## Added 30 Dec 2026

- Eastern Exchange (Qatar), Musandam Exchange (Oman) and BIIECO (Bahrain) publish remittance rates on their own
  homepages and publish no fee, so they appear in the "Fee not published, confirm with provider" group.
- robots.txt rechecked 30 Dec 2026: Eastern Exchange allows all (empty Disallow), Musandam Exchange allows all,
  BIIECO disallows only /wp-admin/. No terms-of-use page restricting reuse was found on any of the three
  (Eastern Exchange has only a privacy policy). No written permission has been received.
- Eastern Exchange lists JOD 5.16 and OMR 9.48, which are quoted in the reverse direction; the 5% check drops them.
  Its KWD, BHD, EUR and GBP remittance cells show 0 and are skipped.
- Musandam Exchange publishes INR, BDT, PKR, LKR and PHP only (no NPR), so it does not appear on Oman → Nepal.
- BIIECO also lists Cash Pick-Up and Mobile Wallet rates; only the Credit to Account rate is shown.

## Added 31 Dec 2026

- **Lotus Remit** (Lotus Group ENT SDN BHD, licensed Malaysian MSB): publishes live MYR exchange rates and per-transfer
  fees for 7 destinations (including Nepal at 10 MYR fee; Pakistan free above RM850) on /transaction-fees.
  robots.txt allows /transaction-fees (Crawl-delay: 1; we fetch one URL every 30 minutes) and /terms-conditions does not
  forbid republishing.
- **SBI Cosmoney** (licensed South Korean small-amount overseas remittance operator): publishes live KRW exchange rates,
  KST lock timestamps, and bank-transfer FEE_OUT fees for 16 destinations (including Nepal at 5,000 KRW fee) on
  /?lang=en. robots.txt explicitly allows /?*lang=* and /terms-privacy does not forbid republishing.
- Re-checked weak Nepal routes (31 Dec 2026):
  - **Saudi Arabia (SA)**: Ersal (HTTP 503); Fawri/Bank AlJazira, TeleMoney/ANB, QuickPay/SNB, Urpay (TLS handshake/EOF
    errors); Alinma Bank/Pay, Friendi Pay, D360 Bank, Tiqmo, Al Amoudi Exchange (no public NPR rate on page).
  - **Malaysia (MY)**: Merchantrade/CIMB (HTTP 403); Hong Leong (HTTP 567); Maybank2u/Public Bank/IME Malaysia
    (timeouts/TLS EOF); MaxMoney/RHB (no public NPR rate).
  - **South Korea (KR)**: WireBarley/Coinshot (HTTP 403); JRF Korea/GmoneyTrans API (TLS EOF); SentBe (no public NPR rate).
  - **Kuwait (KW)**: Gulf Bank (HTTP 403); Dollarco/Aman/Wall Street/City International/KIIEC/Burgan/Al Nada (TLS/cert
    errors); KFH/Joyalukkas/National Exchange KW/UAE Exchange KW (no public NPR rate).
  - **Qatar (QA)**: Al Mana Exchange (prints NEPALI RUPEE 0); Al Mirqab Exchange (no public remittance NPR rate on
    homepage); Arabian Exchange (no NPR); Al Dar/Islamic/Habib/Trust/Al Fardan/Unimoni (TLS/cert errors).

## Added 2 Jan 2027

- **OnlineMoneyTransfer.co.uk** (`omt-gb`): **pending, not read until the owner approves it.** Its
  [API terms](https://onlinemoneytransfer.co.uk/api/terms) allow commercial use with a link beside the figures, the capture time
  and the evidence status. The connector covers 8 UK routes and skips promotions, mid-market rows, copies of Wise's feed, old rows
  and Taptap Send. When checked it had no current rates, so approve it only once it does.
- All sources and the reasons for refusing others: [RATE_ACQUISITION.md](../architecture/RATE_ACQUISITION.md).

## Gulf fees

| Provider | Fee handling |
|---|---|
| Sharaf Exchange | https://www.sharafexchange.ae/service-charges: maximum direct-bank fee per band plus the stated 5% VAT. Shown as "up to". |
| IME Remit | https://imeremit.com.np/service-charge/: ranges only, shown as information. |
| Hadi Express Exchange | PDF schedule excludes VAT without stating the rate and mixes products. Not used. |
| Universal Exchange Center | PDF schedule lists ranges and third-party product fees. Not used. |
| Multinet Trust, Federal, Onyx, Progoti | Only broad ranges or "from" prices. Not used. |
| Purshottam Kanji | Published charge is for currency exchange. Not used. |
| Global, National, City, Al Zaman, Orient, KBE, Al Jadeed | No fee schedule found. |

## Excluded sources

| From | Provider | Status | URL | Reason |
|---|---|---|---|---|
| Australia | OrbitRemit | Excluded | https://www.orbitremit.com/ | Terms restrict reuse, scraping or commercial use. |
| Singapore | SingX | Excluded | https://www.singx.co/ | Terms restrict reuse, scraping or commercial use. |
| South Africa | Mama Money | Excluded | https://www.mamamoney.co.za/ | Terms restrict reuse, scraping or commercial use. |
| Canada | Remitbee | Excluded | https://www.remitbee.com/ | Terms restrict reuse, scraping or commercial use. |
| Australia | PayAngel | Excluded | https://www.payangel.com/ | Terms restrict reuse, scraping or commercial use. |
| Canada | OFX | Excluded | https://www.ofx.com/en-ca/ | Terms restrict reuse, scraping or commercial use. |
| UK | LemFi | Excluded | https://lemfi.com/en-gb | Terms restrict reuse, scraping or commercial use. |
| UK | TransferGo | Excluded | https://www.transfergo.com/ | Terms restrict reuse, scraping or commercial use. |
| UK | ACE Money Transfer | Excluded | https://acemoneytransfer.com/ | Terms restrict reuse, scraping or commercial use. |
| UK | Profee | Excluded | https://www.profee.com/ | Terms restrict reuse, scraping or commercial use. |
| EU | Atlantic Money | Excluded | https://atlantic.money/ | Terms restrict reuse, scraping or commercial use. |
| UK | NALA | Excluded | https://www.nala.com/ | Terms restrict reuse, scraping or commercial use. |
| Singapore | Ample Transfers | Excluded | https://ampletransfers.com/ | Terms restrict reuse, scraping or commercial use. |
| UK | Kapook | Excluded | https://kapookuk.com/ | Terms restrict reuse, scraping or commercial use. |
| Australia | Hai Ha Money Transfer | Excluded | https://www.hhmt.com.au/ | Terms restrict reuse, scraping or commercial use. |
| UK | Grey | Excluded | https://grey.co/send-money/uk-to-bangladesh | Terms restrict reuse, scraping or commercial use. |
| South Korea | ZoltMoney | Excluded | https://zoltmoney.com/en | Terms restrict reuse, scraping or commercial use. |
| Singapore | Smiles | Excluded | https://www.smileswallet.com/singapore/ | Terms restrict reuse, scraping or commercial use. |
| Japan | Japan Remit Finance | Excluded | https://www.jpremit.com/today-rates | Terms restrict reuse, scraping or commercial use. |
| Australia | Ceylon Exchange | Excluded | https://ceylonexchange.com.au/ | Terms restrict reuse, scraping or commercial use. |
| Singapore | ICICI Bank Singapore | Excluded | https://www.icicibank.com.sg/retail-banking/remittances/money2india/exchange-rate | Terms restrict reuse, scraping or commercial use. |
| Thailand | DeeMoney | Excluded | https://www.deemoney.com/ | Terms restrict reuse, scraping or commercial use. |
| Canada | CurrencyFair | Excluded | https://www.currencyfair.com/ | Terms restrict reuse, scraping or commercial use. |
| Malaysia | Merchantrade | Excluded | https://www.merchantrademoney.com/ | HTTP 403 to the fetcher. |
| Singapore | Kabayan Remit | Excluded | https://www.kabayanremit.com/ | HTTP 403 to the fetcher. |
| Japan | SBI Remit | Excluded | https://www.remit.co.jp/en/ | HTTP 403 to the fetcher. |
| Japan | Kyodai Remittance | Excluded | https://www.kyodairemittance.com/ | HTTP 403 to the fetcher. |
| UK | Mukuru | Excluded | https://www.mukuru.com/ | HTTP 403 to the fetcher. |
| Canada | TorFX | Excluded | https://www.torfx.com/ | HTTP 403 to the fetcher. |
| South Korea | WireBarley | Excluded | https://www.wirebarley.com/ | HTTP 403 to the fetcher. |
| Israel | STB Union | Excluded | https://stbunion.com/transfers/ | HTTP 403 to the fetcher. |
| UK | Transfer Galaxy | Excluded | https://transfergalaxy.com/en/home/ | HTTP 403 to the fetcher. |
| US | Placid | Excluded | https://www.placid.net/ | HTTP 403 to the fetcher. |
| US | Vianex | Excluded | https://www.govianex.com/ | HTTP 403 to the fetcher. |
| Malaysia | Max Money | Excluded | https://maxmoney.com.my/ | HTTP 403 to the fetcher. |
| UK | Tonio | Excluded | https://www.tonio.co.uk/ | HTTP 403 to the fetcher. |
| Canada | SBI Canada | Excluded | https://www.sbicanada.com/ | HTTP 403 to the fetcher. |
| Malaysia | eRemit | Excluded | https://www.eremit.com.my/ | HTTP 403 to the fetcher. |
| Japan | Brastel Remit | Excluded | https://www.brastelremit.jp/eng/ | HTTP 503. |
| Hong Kong | Orient Exchange Hong Kong | Excluded | https://orientexchange.com.hk/services/remittance/ | HTTP 503. |
| EU | Unistream | Excluded | https://unistream.com/ | Blocked by robots.txt. |
| Australia | EZRemit | Excluded | https://www.ezremit.com.au/ | Blocked by robots.txt. |
| Malaysia | Valyou | Excluded | https://www.valyou.com.my/ | No usable public provider rate found on the site. |
| Malaysia | GPL Remittance | Excluded | https://gplremittance.com.my/ | No usable public provider rate found on the site. |
| Malaysia | CBL Money Transfer | Excluded | https://www.cblmoneytransfer.com/ | No usable public provider rate found on the site. |
| Singapore | Steadfast Money | Excluded | https://www.steadfastmoney.com/ | No usable public provider rate found on the site. |
| US | Thamel Remit | Excluded | https://www.thamelremit.com/ | No usable public provider rate found on the site. |
| Australia | FlyWorld Money | Excluded | https://flyworldmoney.au/ | No usable public provider rate found on the site. |
| Australia | Rocket Remit | Excluded | https://www.rocketremit.com/ | No usable public provider rate found on the site. |
| US | Boss Money | Excluded | https://www.bossmoney.com/ | No usable public provider rate found on the site. |
| US | Pangea | Excluded | https://www.gopangea.com/ | No usable public provider rate found on the site. |
| South Korea | SentBe | Excluded | https://www.sentbe.com/en | No usable public provider rate found on the site. |
| EU | Moneytrans | Excluded | https://www.moneytrans.eu/ | No usable public provider rate found on the site. |
| South Africa | Hello Paisa | Excluded | https://hellopaisa.co.za/ | No usable public provider rate found on the site. |
| UK | TalkRemit | Excluded | https://talkremit.com/ | No usable public provider rate found on the site. |
| US | ShareMoney | Excluded | https://www.sharemoney.com/us/en | No usable public provider rate found on the site. |
| Hong Kong | EarthRemit | Excluded | https://www.earthremit.com/ | No usable public provider rate found on the site. |
| Singapore | BKK Forex | Excluded | https://bkkforex.com/ | No usable public provider rate found on the site. |
| Malaysia | Akbar Money Changer | Excluded | https://www.akbarmc.com.my/ | No usable public provider rate found on the site. |
| New Zealand | Relianz | Excluded | https://www.relianzforex.com | No usable public provider rate found on the site. |
| New Zealand | Pacific Ezy | Excluded | https://www.pacificezy.com/money-transfer-services/ | No usable public provider rate found on the site. |
| Spain | i-transfer | Excluded | https://www.itransfer.es/en/ | No usable public provider rate found on the site. |
| US | La Nacional | Excluded | https://www.lanacional.com/ | No usable public provider rate found on the site. |
| UK | Opal Transfer | Excluded | https://www.opaltransfer.com/en | No usable public provider rate found on the site. |
| UK | CashMinute | Excluded | https://www.cashminute.com/ | No usable public provider rate found on the site. |
| UK | IFIC UK | Excluded | https://ificuk.co.uk/ | No usable public provider rate found on the site. |
| Israel | Neema | Excluded | https://www.getneema.com/ | No usable public provider rate found on the site. |
| UK | Dahabshiil | Excluded | https://www.dahabshiil.com/ | No usable public provider rate found on the site. |
| UK | Paysend | Excluded | https://paysend.com/en-gb | No usable public provider rate found on the site. |
| US | Xoom | Excluded | https://www.xoom.com/ | No usable public provider rate found on the site. |
| US | Intermex | Excluded | https://www.intermexonline.com/ | No usable public provider rate found on the site. |
| US | Viamericas | Excluded | https://www.viamericas.com/ | No usable public provider rate found on the site. |
| US | DolEx | Excluded | https://www.dolex.com/ | No usable public provider rate found on the site. |
| US | Barri | Excluded | https://www.barri.com/ | No usable public provider rate found on the site. |
| EU | KoronaPay | Excluded | https://koronapay.com/ | No usable public provider rate found on the site. |
| UK | MoneyTO | Excluded | https://moneyto.co.uk/ | No usable public provider rate found on the site. |
| UK | Cassava Remit | Excluded | https://www.cassavaremit.com/ | No usable public provider rate found on the site. |
| Australia | Forex World | Excluded | https://www.forexworld.com.au/ | No usable public provider rate found on the site. |
| Hong Kong | Small World | Excluded | https://www.smallworldfs.com/ | No usable public provider rate found on the site. |
| Japan | Seven Bank | Excluded | https://www.sevenbank.co.jp/intl/en/ | No usable public provider rate found on the site. |
| Malaysia | Lotus Remit | Excluded | https://www.lotusremit.com/ | robots.txt disallows /api/, where the rates come from. |
| UK | Sendwave | Excluded | https://www.sendwave.com/en-gb | WorldRemit brand; partner-only. |
| Israel | Rewire | Excluded | https://www.rewire.co.il/send-money-to-asia-from-israel/ | Remitly brand; partner-only. |
| South Africa | Sikhona | Excluded | https://www.sikhona.co.za/ | Ria brand; partner-only. |
| Australia | KlickEx | Excluded | https://www.klickex.com/ | Embedded rates were dated 16 Dec 2026 (stale). |
| Japan | Japan Remit | Excluded | https://japanremit.com/ | Rates endpoint unavailable. |
| Italy | Money Exchange Italia | Excluded | https://moneyexchangeitalia.it/en/ | Cash buy/sell rates only. |
| UK | Amal Express | Excluded | https://amalexpress.com/ | Uses a third-party market reference, not its own rate. |
| Malaysia | MySheba | Excluded | https://mysheba.top/remittance/ | Not a licensed operator's own rate page. |
| Malaysia | MoneyMatch | Excluded | https://moneymatch.co/ | Terms pages unavailable (robots.txt / HTTP 503). |
| Singapore | Panda Remit | Excluded | https://www.pandaremit.com/ | Terms could not be reviewed. |
| Japan | Yehey Remit | Excluded | https://www.yeheyremit.jp/ | Labels its figure 'Reference rate' and says to confirm the final rate in the app. |
| South Korea | Hanpass | Excluded | https://www.hanpass.com/ | Calculator sends a placeholder member id and shows a promotional zero fee. |
| South Korea | E9pay | Excluded | https://www.e9pay.co.kr/ | Opaque calculator response and terms could not be reviewed. |
| Canada | Knightsbridge FX | Excluded | https://www.knightsbridgefx.com/ | Page shows bank comparison rates, not its own transfer rate. |
| Israel | IsraTransfer | Excluded | https://www.isratransfer.com/transfer-money-israel/ | Indicative mid-market rate only. |
| South Korea | RemitBuddy | Excluded | https://www.remitbuddy.com/ | Comparison site (aggregator). |
| South Korea | GME Remit | Excluded | https://www.gmeremit.com/ | No usable public provider rate found on the site. |
| Japan | PayForex | Excluded | https://www.payforex.net/ | Terms restrict reuse. |
| Kuwait | NBK | Excluded | https://www.nbk.com/kuwait/personal/investments/currency-rates.html | General bank buy/sell table, not a remittance rate. |
| Oman | Global Money Exchange | Excluded | https://globalmoneyexchange.om/rate | No rates published on the page. |
| Oman | First Exchange | Excluded | https://firstexchangeoman.com/ | No rates published on the site. |

Partner-only providers (TapTap Send, MoneyGram, Ria, Xe, Revolut, WorldRemit, Western Union, Remitly) and Instarem are not scraped.
