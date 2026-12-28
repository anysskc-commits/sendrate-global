/*
 * SendRate — single configuration file.
 * Update provider URLs (swap in affiliate links once approved) and Telegram links here.
 * Every link on the site is read from this file.
 */
window.SENDRATE_CONFIG = {
  brand: "SendRate",

  // Live reference-rate source (Frankfurter API v2, no key required).
  ratesApi: "https://api.frankfurter.dev/v2/rates",
  rateSourceLabel: "Frankfurter Central Bank Blend",

  // Estimated multi-provider quotes: informational third-party estimates currently fetched from
  // Wise's comparison endpoint (v4). This is not a guaranteed unauthenticated public production API;
  // partner authorization and a server-side proxy are planned before scaling.
  comparisonApi: "https://api.wise.com/v4/comparisons",

  // Nepal Rastra Bank official forex page (linked on Nepal mode).
  // The NRB API is not called from the browser: in real browsers it returns HTTP 500
  // without CORS headers, which causes console errors.
  nrbPage: "https://www.nrb.org.np/forex/",

  // Origin countries. "primary" ones are shown as flag pills; the rest go in "More countries".
  // wise: per destination, true only where the Wise Comparison API v4 returned at least one
  // non-bank transfer provider in the live probe (26 Dec 2026). KRW, QAR, SAR, KWD, OMR and BHD
  // return 0 providers for both NPR and INR, so the site does not call Wise for them and shows
  // the indicative market rate + provider directory.
  origins: [
    { code: "USD", country: "USA", flag: "🇺🇸", symbol: "$", primary: true, wise: { NPR: true, INR: true } },
    { code: "GBP", country: "UK", flag: "🇬🇧", symbol: "£", primary: true, wise: { NPR: true, INR: true } },
    { code: "AUD", country: "Australia", flag: "🇦🇺", symbol: "A$", primary: true, wise: { NPR: true, INR: true } },
    { code: "CAD", country: "Canada", flag: "🇨🇦", symbol: "C$", primary: true, wise: { NPR: true, INR: true } },
    { code: "EUR", country: "Europe", flag: "🇪🇺", symbol: "€", primary: true, wise: { NPR: true, INR: true } },
    { code: "AED", country: "UAE", flag: "🇦🇪", symbol: "", primary: true, wise: { NPR: true, INR: true } },
    { code: "JPY", country: "Japan", flag: "🇯🇵", symbol: "¥", primary: true, wise: { NPR: true, INR: true } },
    { code: "KRW", country: "South Korea", flag: "🇰🇷", symbol: "₩", primary: false, wise: { NPR: false, INR: false } },
    { code: "QAR", country: "Qatar", flag: "🇶🇦", symbol: "", primary: false, wise: { NPR: false, INR: false } },
    { code: "SAR", country: "Saudi Arabia", flag: "🇸🇦", symbol: "", primary: false, wise: { NPR: false, INR: false } },
    { code: "MYR", country: "Malaysia", flag: "🇲🇾", symbol: "RM", primary: false, wise: { NPR: true, INR: true } },
    { code: "KWD", country: "Kuwait", flag: "🇰🇼", symbol: "", primary: false, wise: { NPR: false, INR: false } },
    { code: "OMR", country: "Oman", flag: "🇴🇲", symbol: "", primary: false, wise: { NPR: false, INR: false } },
    { code: "BHD", country: "Bahrain", flag: "🇧🇭", symbol: "", primary: false, wise: { NPR: false, INR: false } },
    { code: "SGD", country: "Singapore", flag: "🇸🇬", symbol: "S$", primary: false, wise: { NPR: true, INR: true } },
    { code: "NZD", country: "New Zealand", flag: "🇳🇿", symbol: "NZ$", primary: false, wise: { NPR: true, INR: true } },
    { code: "HKD", country: "Hong Kong", flag: "🇭🇰", symbol: "HK$", primary: false, wise: { NPR: true, INR: true } },
    { code: "CHF", country: "Switzerland", flag: "🇨🇭", symbol: "", primary: false, wise: { NPR: true, INR: true } },
    { code: "SEK", country: "Sweden", flag: "🇸🇪", symbol: "", primary: false, wise: { NPR: true, INR: true } },
    { code: "NOK", country: "Norway", flag: "🇳🇴", symbol: "", primary: false, wise: { NPR: true, INR: true } },
    { code: "DKK", country: "Denmark", flag: "🇩🇰", symbol: "", primary: false, wise: { NPR: true, INR: true } }
  ],
  sources: ["USD", "GBP", "AUD", "CAD", "EUR", "AED", "JPY", "KRW", "QAR", "SAR", "MYR", "KWD", "OMR", "BHD", "SGD", "NZD", "HKD", "CHF", "SEK", "NOK", "DKK"],
  destinations: {
    NPR: { country: "Nepal", flag: "🇳🇵", symbol: "Rs" },
    INR: { country: "India", flag: "🇮🇳", symbol: "₹" }
  },

  // Telegram links. Replace the placeholder usernames once the bot and channels exist.
  // While "ready" is false the site shows the Telegram card as an "Upcoming feature" (no disabled or broken links).
  telegram: {
    ready: false,
    bot: "https://t.me/SendRateAlertBot",
    nepalChannel: "https://t.me/SendRateNepal",
    indiaChannel: "https://t.me/SendRateIndia"
  },

  // Provider directory. "url" is the official site today; replace with your affiliate
  // tracking link after approval. "destinations" controls which mode shows the card.
  providers: [
    {
      name: "Wise",
      alias: "wise",
      url: "https://wise.com/",
      destinations: ["NPR", "INR"],
      payouts: {
        NPR: ["Bank transfer"],
        INR: ["Bank transfer", "UPI"]
      },
      speed: {
        NPR: "Often same day to Nepali banks; exact timing shown at checkout.",
        INR: "UPI usually instant; bank deposits often within 1 working day."
      }
    },
    {
      name: "Remitly",
      alias: "remitly",
      url: "https://www.remitly.com/",
      destinations: ["NPR", "INR"],
      payouts: {
        NPR: ["Bank deposit", "Mobile wallet", "Cash pickup"],
        INR: ["Bank deposit", "Cash pickup"]
      },
      speed: {
        NPR: "Express (card-funded) can arrive in minutes; Economy 3–5 business days.",
        INR: "Express can arrive in minutes; Economy takes a few business days."
      }
    },
    {
      name: "WorldRemit",
      alias: "world-remit",
      url: "https://www.worldremit.com/",
      destinations: ["NPR", "INR"],
      payouts: {
        NPR: ["Bank transfer", "Mobile wallet (e.g. Khalti)", "Cash pickup"],
        INR: ["Bank transfer"]
      },
      speed: {
        NPR: "Mobile wallet and bank transfers often arrive in minutes.",
        INR: "Often within minutes to the same day."
      }
    },
    {
      name: "Xe",
      alias: "xe",
      url: "https://www.xe.com/",
      destinations: ["NPR", "INR"],
      payouts: {
        NPR: ["Bank deposit", "Mobile wallet (eSewa, IME Pay, Khalti)", "Cash pickup (app)"],
        INR: ["Bank deposit"]
      },
      speed: {
        NPR: "Minutes up to 3 business days, depending on payment method.",
        INR: "Many transfers arrive the same day; ACH typically 1–3 business days."
      }
    },
    {
      name: "Ria",
      alias: "ria",
      url: "https://www.riamoneytransfer.com/",
      destinations: ["NPR", "INR"],
      payouts: {
        NPR: ["Bank deposit", "Cash pickup"],
        INR: ["Bank deposit", "Cash pickup"]
      },
      speed: {
        NPR: "Cash pickup can be ready in minutes; bank deposit timing varies.",
        INR: "Cash pickup can be ready in minutes; bank deposit timing varies."
      }
    },
    {
      name: "Western Union",
      alias: "western-union",
      url: "https://www.westernunion.com/",
      destinations: ["NPR", "INR"],
      payouts: {
        NPR: ["Cash pickup", "Bank deposit", "Mobile wallet"],
        INR: ["Bank deposit", "Cash pickup"]
      },
      speed: {
        NPR: "Cash pickup can be ready in minutes; bank deposits typically take 1–2 business days.",
        INR: "Cash pickup in minutes; bank deposits vary by payment method."
      }
    },
    {
      name: "Taptap Send",
      alias: "taptap-send",
      url: "https://www.taptapsend.com/",
      detailsUrl: "https://support.taptapsend.com/en/receiving-countries/how-can-i-send-money-to-nepal",
      destinations: ["NPR"],
      payouts: {
        NPR: ["Bank transfer", "Mobile wallet (IME Pay, Khalti, Prabhu Pay)", "Cash pickup"]
      },
      speed: {
        NPR: "TapTap Send Nepal support (checked Dec 2026): 95% of transfers arrive in under 5 minutes. Bank transfers are processed on weekdays; weekend transfers process Monday and may take up to 2 working days to appear."
      }
    }
  ],

  // Official websites for providers that can appear in the Wise Comparison feed but are not
  // in the directory above. Replace with affiliate tracking links after approval.
  providerLinks: {
    "wise": "https://wise.com/",
    "remitly": "https://www.remitly.com/",
    "world-remit": "https://www.worldremit.com/",
    "western-union": "https://www.westernunion.com/",
    "xoom": "https://www.xoom.com/",
    "skrill": "https://www.skrill.com/",
    "ofx": "https://www.ofx.com/",
    "paypal": "https://www.paypal.com/",
    "moneygram": "https://www.moneygram.com/",
    "xe": "https://www.xe.com/",
    "ria": "https://www.riamoneytransfer.com/",
    "taptap-send": "https://www.taptapsend.com/"
  },

  // Never shown (Instarem is closing individual remittances on 31 Jan 2027).
  excludedAliases: ["instarem"]
};
