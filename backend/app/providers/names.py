"""Company-name normalisation and matching, used to link feed items to NSE symbols."""
from __future__ import annotations

import re

_SUFFIX = re.compile(
    r"\b(limited|ltd\.?|ltd|private|pvt\.?|corporation|corp\.?|company|co\.?|inc\.?|the)\b", re.IGNORECASE
)
_NON_ALNUM = re.compile(r"[^a-z0-9& ]+")
_WS = re.compile(r"\s+")


def normalize(name: str) -> str:
    """'Axis Bank Ltd.' -> 'axis bank';  'Tata Consultancy Services Limited' -> 'tata consultancy services'."""
    n = name.lower().replace("&amp;", "&")
    n = _SUFFIX.sub(" ", n)
    n = _NON_ALNUM.sub(" ", n)
    return _WS.sub(" ", n).strip()


def short_name(name: str) -> str:
    """Display-friendly name without the legal suffix: 'Infosys Limited' -> 'Infosys'."""
    n = re.sub(r"\s+(limited|ltd\.?)\s*$", "", name.strip(), flags=re.IGNORECASE)
    return n.strip()


# Words that are also tickers and would cause false matches in headlines.
_AMBIGUOUS_TICKERS = {"IDEA", "GAIL", "SAIL", "STAR", "JUST", "BEST", "GOOD", "HOME", "ZEE", "INDIA", "LIFE"}


# Tickers that are also common abbreviations. A mention only counts when the text does not look like the other
# meaning, or when it also has an unmistakable company form. symbol -> (other-meaning context, company context)
_CONTEXT_RULES: dict[str, tuple[re.Pattern, re.Pattern]] = {
    "ITC": (  # Input Tax Credit (GST)
        re.compile(r"\b(GST|GSTAT|CGST|SGST|IGST|GSTR|input tax|tax credit|availed|availment|reversal|ineligible|"
                   r"tax demand|show cause|refund|tribunal|AAR|assessee|reverse charge|supplier|QRMP|GSTN|e-way|"
                   r"fake (firms?|invoices?|bills?)|bogus|TaxGuru|"
                   r"International Trade Commission|USITC|Section 337|anti-dumping)\b", re.IGNORECASE),
        re.compile(r"\bITC (Ltd|Limited|shares?|stock|Hotels|Infotech|board|Q[1-4]|results?|FMCG|cigarettes?)\b|"
                   r"\bITC['’]s\b", re.IGNORECASE),
    ),
    "TCS": (  # Tax Collected at Source
        re.compile(r"\b(tax collected at source|206C|TDS|ITAT|assessee|TaxGuru|income tax|LRS|remittance|"
                   r"TCS (rate|rates|provisions?|credit|on sale|on foreign|u/s|under section|return|certificate))\b",
                   re.IGNORECASE),
        re.compile(r"\b(Tata Consultancy|TCS (Ltd|Limited|shares?|stock|Q[1-4]|results?|board|CEO|chairman|deal|"
                   r"partnership|contract|employees|layoffs?|hiring)|TCS['’]s)\b", re.IGNORECASE),
    ),
}

# Income-tax tribunal stories ("cash deposited in an SBI account ... ITAT remanded the addition") are about a
# taxpayer, not about the bank where the money sat.
_TAX_CASE = re.compile(r"\b(ITAT|assessee|CIT\s*\(A\)|u/s|section 69A?|cash deposits?|unexplained|addition (made|of|to))\b",
                       re.IGNORECASE)
_BANK_NEWS = re.compile(r"\b(shares?|stock|Q[1-4]|quarterly|results?|net profit|NPAs?|NIM|deposits growth|loan growth|"
                        r"board|chairman|CEO|CFO|RBI (fine|penalty|action))\b", re.IGNORECASE)
for _bank in ("SBIN", "HDFCBANK", "ICICIBANK", "AXISBANK", "KOTAKBANK", "PNB", "BANKBARODA", "CANBK", "UNIONBANK",
              "INDUSINDBK", "IDFCFIRSTB", "BANKINDIA", "FEDERALBNK", "YESBANK", "IOB", "CENTRALBK", "INDIANB", "UCOBANK"):
    _CONTEXT_RULES[_bank] = (_TAX_CASE, _BANK_NEWS)


def default_aliases(symbol: str, name: str) -> list[str]:
    aliases = {short_name(name)}
    if symbol.isalpha() and len(symbol) >= 3 and symbol not in _AMBIGUOUS_TICKERS:
        aliases.add(symbol)
    return sorted(a for a in aliases if a)


def context_rejects(symbol: str, text: str) -> bool:
    """True when the text uses the symbol's name in another sense (e.g. ITC = input tax credit)."""
    rule = _CONTEXT_RULES.get(symbol)
    return bool(rule and rule[0].search(text) and not rule[1].search(text))


def build_matcher(entries: dict[str, list[str]]):
    """entries: symbol -> aliases. Returns fn(text) -> list of matched symbols.

    All-caps aliases (tickers) match case-sensitively; names match case-insensitively on word boundaries.
    """
    patterns: list[tuple[str, re.Pattern]] = []
    for symbol, aliases in entries.items():
        for a in aliases:
            if not a or len(a) < 3:
                continue
            flags = 0 if a.isupper() else re.IGNORECASE
            patterns.append((symbol, re.compile(r"(?<![A-Za-z0-9])" + re.escape(a) + r"(?![A-Za-z0-9])", flags)))

    def match(text: str) -> list[str]:
        found: list[str] = []
        for symbol, p in patterns:
            if symbol not in found and p.search(text):
                if context_rejects(symbol, text):
                    continue  # e.g. "ITC" in a GST ruling means input tax credit, not ITC Ltd
                found.append(symbol)
        return found

    return match
