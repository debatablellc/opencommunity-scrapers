"""
normalize/tagger.py
-------------------
Keyword-based topic tagging for MeetingAsset records. Works across all states.

Tags derive from three signals:
  1. body_name  — which governing body (planning commission, ZBA, etc.)
  2. title      — document title often names the agenda item or topic
  3. asset_type — agenda / minutes / packet / notice

Body-type tags (from body_name):
  city-council, township-board, county-board, school-board,
  planning-commission, zba, dda, bra, parks-commission,
  road-commission, library-board, airport-authority,
  election-commission, fire-commission, police-commission,
  utility-board, harbor-commission, community-board,
  water-district, transit-authority, special-district

Topic tags (from title + body_name):
  Core:     zoning, budget, roads, parks, public-safety, environment,
            housing, development, ordinance, personnel, water, schools,
            public-hearing, election, tax
  Tech:     data-center, ai, broadband, moratorium, tax-abatement,
            energy, solar, wind-energy, ev-charging, mining
  Local:    short-term-rental, cannabis, harbor, tribal, virtual-meeting
            warehouse, hospital, insurance, childcare, pension,
            manufactured-housing, transit, stormwater, food-access
  Election: police-accountability, rent-control, homelessness,
            immigration, redistricting, recall, housing-mandate, book-ban

Document-type tag (always added from asset_type):
  agenda, minutes, packet, notice, document
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from opencommunity.schema import MeetingAsset


# ---------------------------------------------------------------------------
# Body-type tag rules
# Each tuple: (tag, [patterns that match body_name, case-insensitive])
# ---------------------------------------------------------------------------
_BODY_TAGS: list[tuple[str, list[str]]] = [
    ("city-council",        ["city council", "city commission", r"\bcity\b.*\bcouncil\b"]),
    ("township-board",      ["board of trustees", "township board", "supervisor.*board"]),
    ("county-board",        ["board of commissioners", "county board"]),
    ("school-board",        ["board of education", "school board"]),
    ("planning-commission", ["planning commission", "planning & zoning"]),
    ("zba",                 [r"\bZBA\b", "zoning board", "board of appeals", "board of zoning"]),
    ("dda",                 [r"\bDDA\b", "downtown development authority"]),
    ("bra",                 [r"\bBRA\b", "brownfield redevelopment"]),
    ("parks-commission",    ["parks.*commission", "parks.*recreation.*board",
                             "parks.*land preservation", r"\bparks\b.*\bboard\b"]),
    ("road-commission",     ["road commission"]),
    ("library-board",       ["library board", "library commission"]),
    ("airport-authority",   ["airport authority"]),
    ("election-commission", ["election commission"]),
    ("fire-commission",     ["fire commission", "fire board"]),
    ("police-commission",   ["police commission", "public safety commission"]),
    ("utility-board",       ["utility board", "electric.*board", "water.*board",
                             "utilities.*commission", "public.*utility"]),
    ("harbor-commission",   ["harbor commission", "harbor.*board", "port authority",
                             "marina.*board", "waterfront.*authority"]),

    # Multi-state body types
    ("community-board",     [r"\bcommunity board\b", r"\bneighborhood council\b",
                             r"\bcommunity advisory\b"]),
    ("water-district",      [r"\bwater district\b", r"\birrigation district\b",
                             r"\bflood control district\b", r"\bsanitation district\b"]),
    ("transit-authority",   [r"\btransit authority\b", r"\bMTA\b", r"\bRTA\b",
                             r"\bRTD\b", r"\btransportation authority\b",
                             r"\bmetro transit\b", r"\brapid transit\b"]),
    ("special-district",    [r"\bspecial district\b", r"\bcommunity services district\b",
                             r"\bmunicipal utility district\b", r"\bMUD\b",
                             r"\bpublic utilities district\b"]),
]

# ---------------------------------------------------------------------------
# Topic tag rules
# Each tuple: (tag, [patterns matched against title + body_name combined])
# ---------------------------------------------------------------------------
_TOPIC_TAGS: list[tuple[str, list[str]]] = [
    ("zoning",          [r"\bzon(ing|e)\b", r"\bvariance\b", r"\brezoning\b",
                         r"\bspecial use\b", r"\bconditional use\b",
                         r"\bsite plan\b", r"\bpreliminary plat\b", r"\bfinal plat\b"]),
    ("budget",          [r"\bbudget\b", r"\bappropriation\b", r"\bmillage\b",
                         r"\bfiscal year\b", r"\btax rate\b", r"\bmill\b levy\b",
                         r"\bfinancial\b", r"\baudit\b", r"\bfund\b balance\b"]),
    ("roads",           [r"\broad\b", r"\bstreet\b", r"\btraffic\b",
                         r"\bintersection\b", r"\bsidewalk\b", r"\bpathway\b",
                         r"\btransportation\b", r"\bbridge\b", r"\bpaving\b"]),
    ("parks",           [r"\bpark\b", r"\brecreation\b", r"\btrail\b",
                         r"\bplayground\b", r"\bopen space\b", r"\bpickleball\b"]),
    ("public-safety",   [r"\bpolice\b", r"\bsheriff\b", r"\bfire department\b",
                         r"\bemergency services\b", r"\b911\b", r"\bpublic safety\b"]),
    ("environment",     [r"\bPFAS\b", r"\bcontaminat\b", r"\bwetland\b",
                         r"\bstormwater\b", r"\benvironmental\b", r"\bfloodplain\b",
                         r"\bsustainability\b", r"\bclimate\b"]),
    ("housing",         [r"\bhousing\b", r"\baffordable\b", r"\bresidential\b",
                         r"\bhomeless\b", r"\brent\b assistance\b"]),
    ("development",     [r"\bdevelopment\b", r"\bpermit\b", r"\bconstruction\b",
                         r"\bbuilding\b", r"\bsubdivision\b", r"\bannexation\b",
                         r"\bdemolition\b"]),
    ("ordinance",       [r"\bordinance\b", r"\bresolution\b", r"\bamendment\b",
                         r"\bcode\b.*\bupdate\b", r"\bpolicy\b"]),
    ("personnel",       [r"\bpersonnel\b", r"\bhiring\b", r"\bappointment\b",
                         r"\bresignation\b", r"\bretirement\b", r"\bwage\b",
                         r"\bsalary\b", r"\bcollective bargaining\b"]),
    ("water",           [r"\bwater\b", r"\bsewer\b", r"\butility\b",
                         r"\bwastewater\b", r"\bdrinking water\b"]),
    ("schools",         [r"\bschool\b", r"\bcurriculum\b", r"\bstudent\b",
                         r"\beducation\b", r"\bteacher\b", r"\bdistrict\b.*\bschool\b"]),
    ("public-hearing",  [r"\bpublic hearing\b", r"\bpublic comment\b",
                         r"\bcitizen comment\b", r"\bopen forum\b"]),
    ("election",        [r"\belection\b", r"\bballot\b", r"\bcandidate\b",
                         r"\bvote\b.*\boffice\b", r"\bcertif.*election\b"]),
    ("data-center",     [r"\bdata cent(?:er|re)\b", r"\bserver farm\b",
                         r"\bco.?location\b", r"\bcoloc(?:ation)?\b",
                         r"\bhyperscale\b", r"\bcomputing facilit",
                         r"\bcloud facilit", r"\bcomputing campus\b",
                         r"\bcrypto(?:currency)? mining\b", r"\bbitcoin mining\b",
                         r"\bdigital infrastructure\b",
                         r"\bAmazon.*data", r"\bMicrosoft.*data",
                         r"\bGoogle.*data", r"\bMeta.*data",
                         r"\bApple.*data", r"\bNvidia.*data"]),
    ("ai",              [r"\bartificial intelligence\b", r"\bmachine learning\b",
                         r"\bdeep learning\b", r"\blarge language model\b",
                         r"\bLLM\b", r"\bgenerative AI\b", r"\bgen(?:erative)? AI\b",
                         r"\bChatGPT\b", r"\bOpenAI\b", r"\bGemini\b",
                         r"\bCopilot\b.*\bAI\b", r"\bAI\b.*\bpolicy\b",
                         r"\bAI\b.*\buse policy\b", r"\bAI\b.*\btools?\b",
                         r"\bAI\b.*\bclassroom\b", r"\bAI\b.*\bworkforce\b",
                         r"\bautomation\b.*\bjobs?\b", r"\bAI\b.*\bgovernance\b",
                         r"\bAI\b.*\bregulat", r"\bAI\b.*\bstrategy\b",
                         r"\bAI\b.*\binfrastructure\b"]),
    ("broadband",       [r"\bbroadband\b", r"\bfiber\b.*\binternet\b",
                         r"\binternet\b.*\binfrastructure\b",
                         r"\bdigital divide\b", r"\binternet access\b",
                         r"\bhigh.speed internet\b", r"\btelecommunication\b",
                         r"\bISP\b", r"\bfixed wireless\b"]),
    ("moratorium",      [r"\bmoratorium\b", r"\btemporary ban\b",
                         r"\bpause.*permit\b", r"\bstudy period\b"]),
    ("tax-abatement",   [r"\btax abatement\b", r"\bpersonal property tax exemption\b",
                         r"\bindustrial facilities exemption\b",
                         r"\beconomic development agreement\b",
                         r"\btax incentive\b", r"\btax capture\b",
                         r"\bpilot agreement\b", r"\bpayment in lieu of taxes\b",
                         r"\bTIF\b", r"\btax increment financ",
                         r"\benterprise zone\b", r"\bopportunity zone\b"]),
    ("energy",          [r"\bmegawatt\b", r"\bMW\b", r"\bsubstation\b",
                         r"\belectrical capacity\b", r"\bpower demand\b",
                         r"\butility upgrade\b", r"\bgrid\b.*\bupgrade\b",
                         r"\brenewable energy\b", r"\bclean energy\b",
                         r"\bpower purchase agreement\b", r"\bPPA\b"]),
    ("solar",           [r"\bsolar\b", r"\bphotovoltaic\b", r"\bPV\b.*\bpanel\b",
                         r"\bsolar farm\b", r"\bsolar array\b",
                         r"\bsolar.*special use\b", r"\bsolar.*permit\b",
                         r"\bground.mounted solar\b", r"\bsolar.*ordinance\b",
                         r"\bsolar.*zoning\b", r"\bsolar.*lease\b"]),
    ("wind-energy",     [r"\bwind turbine\b", r"\bwind farm\b", r"\bwind energy\b",
                         r"\bwind.*special use\b", r"\bwind.*ordinance\b",
                         r"\bwind.*permit\b", r"\baerial wind\b",
                         r"\boffshore wind\b", r"\bwind.*setback\b"]),
    ("short-term-rental", [r"\bshort.term rental\b", r"\bSTR\b",
                            r"\bAirbnb\b", r"\bVRBO\b", r"\bvacation rental\b",
                            r"\bshort.term.*ordinance\b",
                            r"\brental.*registration\b", r"\brental.*license\b",
                            r"\bhome.*sharing\b", r"\bnightly rental\b",
                            r"\bvacation.*home\b.*\bregulat"]),
    ("cannabis",        [r"\bcannabis\b", r"\bmarijuana\b",
                         r"\bdispensary\b", r"\bcultivat.*facility\b",
                         r"\bgrowing facility\b", r"\bprocessing.*marijuana\b",
                         r"\bmedical.*marijuana\b", r"\brecreational.*marijuana\b",
                         r"\bsocial.*equity.*cannabis\b", r"\bcannabis.*permit\b",
                         r"\bcannabis.*ordinance\b", r"\bcannabis.*zoning\b",
                         r"\bmicrobusiness\b"]),
    ("harbor",          [r"\bharbor\b", r"\bmarina\b", r"\bboat.*launch\b",
                         r"\bboat ramp\b", r"\bseawall\b", r"\bpier\b",
                         r"\bdock\b.*\bpermit\b", r"\bwaterfront\b.*\bdevelopment\b",
                         r"\bferry\b", r"\bport\b.*\bfacil"]),
    ("tribal",          [r"\btribal\b", r"\btribe\b", r"\bband of.*Indians?\b",
                         r"\bNative American\b", r"\bindigenous\b",
                         r"\bsovereign\b.*\bnation\b",
                         r"\bfirst nation\b", r"\btribal nation\b",
                         r"\btribal land\b", r"\btribal government\b"]),
    ("tax",             [r"\btax\b", r"\bassessment\b", r"\bproperty value\b",
                         r"\bboard of review\b", r"\bdbor\b"]),
    ("virtual-meeting", [r"\bvirtual\b.*\bmeeting\b", r"\bonline\b.*\bmeeting\b",
                         r"\bhybrid\b.*\bmeeting\b", r"\bremote\b.*\bmeeting\b",
                         r"\bvirtual\b.*\bsession\b", r"\bjoin\b.*\bonline\b",
                         r"\bjoin\b.*\bvirtually\b", r"\bzoom\b.*\bmeeting\b",
                         r"\bteams\b.*\bmeeting\b", r"\bwebex\b.*\bmeeting\b"]),

    # ---------------------------------------------------------------------------
    # New topic patterns — added 2026-04-07 for TOPICS-UNIVERSE expansion
    # ---------------------------------------------------------------------------
    ("warehouse",       [r"\bwarehouse\b", r"\bfulfillment cent(?:er|re)\b",
                         r"\bdistribution cent(?:er|re)\b", r"\blogistics park\b",
                         r"\blogistics cent(?:er|re)\b", r"\bload(?:ing)?\s+dock\b",
                         r"\btruck\s+terminal\b", r"\bfreight\s+facilit",
                         r"\bindustrial.*logistics\b"]),

    ("hospital",        [r"\bhospital\b", r"\bemergency\s+(?:room|department|dept)\b",
                         r"\bER\b.*\bclosur", r"\bhealth\s+system\b.*\bclosur",
                         r"\bcritical\s+access\s+hospital\b", r"\brunning\s+hospital\b",
                         r"\bhospital.*acqui", r"\bhealth\s+campus\b"]),

    ("insurance",       [r"\binsurance\b.*\brate\b", r"\bpremium\s+increas",
                         r"\bpolicy\s+non.?renewal\b", r"\bflood\s+insurance\b",
                         r"\bNFIP\b", r"\bhomeowner.*insur", r"\bproperty\s+insur",
                         r"\binsurer.*exit\b", r"\binsurer.*withdraw"]),

    ("childcare",       [r"\bchildcare\b", r"\bchild\s+care\b", r"\bdaycare\b",
                         r"\bday\s+care\b", r"\bpre.?k\b", r"\bpreschool\b",
                         r"\bhead\s+start\b", r"\binfant\s+care\b",
                         r"\bchildcare\s+desert\b", r"\bchildcare.*provider\b"]),

    ("pension",         [r"\bpension\b", r"\bOPEB\b", r"\bretirement\s+system\b",
                         r"\bunfunded\s+(?:pension\s+)?liability\b", r"\bactuarial\b",
                         r"\bdefined\s+benefit\b", r"\bpension\s+obligation\b",
                         r"\bretirement\s+fund\b"]),

    ("ev-charging",     [r"\belectric\s+vehicle\b", r"\bEV\s+charg", r"\bcharging\s+station\b",
                         r"\bNEVI\b", r"\bLevel\s+[23]\s+charg", r"\bfast\s+charg",
                         r"\bDC\s+fast\s+charg", r"\bEVSE\b"]),

    ("mining",          [r"\blithium\b", r"\bcritical\s+mineral\b",
                         r"\bmine\b.*\bpermit\b", r"\bmining\s+permit\b",
                         r"\bgravel\s+mining\b", r"\bsand\s+mining\b",
                         r"\bextraction\s+permit\b", r"\bquarry\b.*\bpermit\b",
                         r"\bcobalt\b", r"\bnickel\b.*\bmin"]),

    ("manufactured-housing", [r"\bmobile\s+home\s+park\b", r"\bmanufactured\s+hous",
                               r"\blot\s+rent\b", r"\bmanufactured\s+home\b",
                               r"\bMHC\b", r"\bmanufactured\s+communit"]),

    ("transit",         [r"\bpublic\s+transit\b", r"\bbus\s+(?:route|service|rapid|line)\b",
                         r"\bBRT\b", r"\blight\s+rail\b", r"\btransit\s+authority\b",
                         r"\bOTA\b", r"\bRTA\b", r"\bsubway\b",
                         r"\btransit\s+millage\b", r"\bfare\b.*\btransit"]),

    ("stormwater",      [r"\bstormwater\b", r"\bdrain\s+commission\b",
                         r"\bflood(?:ing|plain)?\b", r"\bwatershed\b",
                         r"\bMS4\b", r"\bculvert\b", r"\bdrain.*district\b"]),

    ("food-access",     [r"\bgrocery\b", r"\bfood\s+desert\b", r"\bfood\s+access\b",
                         r"\bfood\s+bank\b", r"\bEBT\b.*\baccept",
                         r"\bsupermarket\b.*\bclos", r"\bfresh\s+food\b.*\baccess"]),

    # ── Cross-state topics for 2026 election coverage ─────────────────────
    ("police-accountability", [r"\bpolice\s+(?:reform|oversight|accountability)\b",
                               r"\bcivilian\s+(?:oversight|review)\b",
                               r"\bconsent\s+decree\b", r"\bCPRA\b",
                               r"\buse\s+of\s+force\s+(?:policy|training|review)\b",
                               r"\bpolice\s+union\s+contract\b",
                               r"\bdefund\s+(?:the\s+)?police\b",
                               r"\bco-responder\b", r"\bcommunity\s+safety\b.*\balternative\b",
                               r"\bpolice\s+staffing\b", r"\bSRO\b.*\b(?:contract|agreement|removal)\b"]),

    ("rent-control",    [r"\brent\s+control\b", r"\brent\s+stabilization\b",
                         r"\brent\s+(?:increase\s+)?cap\b", r"\brent\s+ordinance\b",
                         r"\brent\s+regulation\b", r"\bjust\s+cause\s+eviction\b",
                         r"\beviction\s+moratorium\b", r"\beviction\s+protection\b",
                         r"\brent\s+board\b", r"\btenants?\s+rights\b"]),

    ("homelessness",    [r"\bhomeless\s+(?:encampment|shelter|service|response|sweep)\b",
                         r"\bunsheltered\b", r"\bpoint-in-time\s+count\b",
                         r"\bsafe\s+parking\b", r"\bsafe\s+sleep\b",
                         r"\bnavigation\s+center\b", r"\btransitional\s+housing\b",
                         r"\bpermanent\s+supportive\s+housing\b",
                         r"\bHUD\b.*\b(?:homeless|housing)\b",
                         r"\bemergency\s+shelter\s+(?:siting|permit|agreement)\b",
                         r"\bhomeless\s+(?:funding|levy|measure)\b"]),

    ("immigration",     [r"\bsanctuary\s+(?:city|county|jurisdiction)\b",
                         r"\bICE\s+(?:cooperation|detainer|hold|enforcement)\b",
                         r"\bimmigrant\s+(?:services|protection|rights)\b",
                         r"\bundocumented\b", r"\bDACA\b",
                         r"\bimmigration\s+enforcement\b",
                         r"\bborder\s+(?:enforcement|security|policy)\b",
                         r"\bmigrant\s+shelter\b", r"\basylum\s+seeker\b",
                         r"\blanguage\s+access\b"]),

    ("redistricting",   [r"\bredistric\b", r"\bward\s+(?:boundary|line|map)\b",
                         r"\bdistrict\s+(?:line|boundary|map)\b",
                         r"\breapportionment\b", r"\bdistricting\s+commission\b",
                         r"\bvoting\s+district\b", r"\belection\s+district\b"]),

    ("recall",          [r"\brecall\s+(?:election|petition|effort|campaign)\b",
                         r"\brecall\s+vote\b", r"\bsubject\s+to\s+recall\b",
                         r"\brecall\s+measure\b"]),

    ("housing-mandate", [r"\bRHNA\b", r"\bhousing\s+element\b",
                         r"\bADU\s+ordinance\b", r"\baccessory\s+dwelling\b",
                         r"\bSB\s*9\b", r"\bSB\s*10\b",
                         r"\bCity\s+of\s+Yes\b", r"\bupzoning\b",
                         r"\bmandatory\s+inclusionary\b",
                         r"\btransit-oriented\s+development\b", r"\bTOD\b",
                         r"\bNIMBY\b", r"\bYIMBY\b",
                         r"\bhousing\s+density\s+(?:mandate|requirement|law)\b"]),

    ("book-ban",        [r"\bbook\s+ban\b", r"\bbook\s+remov",
                         r"\bcurriculum\s+(?:review|challenge|restrict)",
                         r"\bparental\s+rights\b.*\bcurriculum\b",
                         r"\blibrary\s+mater",
                         r"\bchallenge\b.*\bbook\b",
                         r"\brestrict.*\bmaterial\b"]),
]

# Pre-compile all patterns for speed
_BODY_TAG_RE: list[tuple[str, list[re.Pattern]]] = [
    (tag, [re.compile(p, re.IGNORECASE) for p in patterns])
    for tag, patterns in _BODY_TAGS
]

_TOPIC_TAG_RE: list[tuple[str, list[re.Pattern]]] = [
    (tag, [re.compile(p, re.IGNORECASE) for p in patterns])
    for tag, patterns in _TOPIC_TAGS
]


def tag_asset(asset: "MeetingAsset") -> list[str]:
    """
    Return a list of tags for this asset based on body_name, title, and asset_type.
    Always includes the asset_type as a tag.
    Tags are sorted and deduplicated.
    """
    tags: set[str] = set()

    # Always add document type (skip if unset or unknown)
    if asset.asset_type in ("agenda", "minutes", "packet", "notice", "document"):
        tags.add(asset.asset_type)

    body = asset.body_name or ""
    title = asset.title or ""
    search_text = f"{body} {title}"

    # Body-type tags
    for tag, patterns in _BODY_TAG_RE:
        for pattern in patterns:
            if pattern.search(body):
                tags.add(tag)
                break

    # Topic tags
    for tag, patterns in _TOPIC_TAG_RE:
        for pattern in patterns:
            if pattern.search(search_text):
                tags.add(tag)
                break

    return sorted(tags)


def tag_assets(assets: list["MeetingAsset"]) -> None:
    """Tag all assets in place."""
    for asset in assets:
        asset.tags = tag_asset(asset)
