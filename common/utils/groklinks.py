# coding=utf-8
import json
import re
import urllib

import requests
from bs4 import BeautifulSoup
from django.core.exceptions import ImproperlyConfigured
from django.templatetags.static import static
from django.utils.html import format_html
from django.utils.safestring import mark_safe


class Site:
    def __init__(
        self,
        name,
        long_name=None,
        classname=None,
        title_format=None,
        url=None,
        allowed_schemes=None,
        allowed_hostnames=None,
        icon_path=None,
    ):
        self.name = name
        self.long_name = long_name or name
        self.classname = classname or name.lower().replace(" ", "_")
        self.title_format = title_format or ("%%s on %s" % self.long_name)
        self.icon_path = icon_path or ("images/icons/external_sites/%s.png" % self.classname)

        if url:
            parsed_url = urllib.parse.urlparse(url)

            if parsed_url.query or parsed_url.fragment or (parsed_url.path and parsed_url.path != "/"):
                raise ImproperlyConfigured("Site url %s must not have a path, query or fragment" % url)

            self.base_url = url.rstrip("/")

        # which URL schemes are allowed for this site?
        # Use the explicitly passed list if there is one
        # (or leave it as None if a 'url' param wasn't passed either)
        if allowed_schemes is not None:
            self.allowed_schemes = allowed_schemes
        elif url is None:
            self.allowed_schemes = ["http", "https", "ftp"]
        elif parsed_url.scheme in ("http", "https"):
            # if URL is specified as http OR https, recognise both
            self.allowed_schemes = ["http", "https"]
        else:
            self.allowed_schemes = [parsed_url.scheme]

        # which hostnames are recognised for this site?
        # Use the explicitly passed list if there is one
        # (or leave it as None if a 'url' param wasn't passed either)
        if allowed_hostnames is not None or url is None:
            self.allowed_hostnames = allowed_hostnames
        else:
            # if allowed_schemes indicates that this is a website
            # (and not ftp or something else weird), allow both
            is_website = self.allowed_schemes is not None and (
                "http" in self.allowed_schemes or "https" in self.allowed_schemes
            )
            if is_website and parsed_url.hostname.startswith("www."):
                self.allowed_hostnames = [parsed_url.hostname, parsed_url.hostname.replace("www.", "", 1)]
            elif is_website:
                self.allowed_hostnames = [parsed_url.hostname, "www." + parsed_url.hostname]
            else:
                self.allowed_hostnames = [parsed_url.hostname]

    def matches_url(self, url):
        return (self.allowed_schemes is None or url.scheme in self.allowed_schemes) and (
            self.allowed_hostnames is None or url.hostname in self.allowed_hostnames
        )

    def get_link_html(self, url, subject, link_label=None):
        return format_html(
            '<a href="{url}" style="background-image: url(\'{icon_path}\')" title="{title}">{label}</a>',
            url=url,
            icon_path=static(self.icon_path),
            title=(self.title_format % subject),
            label=link_label or self.name,
        )

    def get_icon_link_html(self, url, subject):
        return format_html(
            '<a href="{url}" title="{title}"><img src="{icon_path}" width="16" height="16" alt="{alt}"></a>',
            url=url,
            icon_path=static(self.icon_path),
            title=(self.title_format % subject),
            alt=self.long_name,
        )


class AbstractBaseUrl:
    def __init__(self, param):
        self.param = param

    @classmethod
    def extract_param(cls, urlstring, url):
        """
        Test whether 'urlstring' is a URL format that we recognise. If so, return a
        parameter (e.g. an item ID, or a file path) that captures the relevant unique
        information in this URL. If not, return None.
        """
        for test in cls.tests:
            m = test(urlstring, url)
            if m is not None:
                return m

    @classmethod
    def match(cls, urlstring, url):
        """
        Test whether 'urlstring' is a URL format that we recognise. If so, return an
        instance of this link class. If not, return None.
        """
        if not cls.site.matches_url(url):
            return None

        param = cls.extract_param(urlstring, url)
        if param is not None:
            return cls(param)

    def __str__(self):
        return self.canonical_format % self.param

    def as_html(self, subject):
        return self.site.get_link_html(str(self), subject, self.link_label)

    def as_icon_link(self, subject):
        return self.site.get_icon_link_html(str(self), subject)

    @property
    def download_link_label(self):
        return urllib.parse.urlparse(str(self)).hostname

    @property
    def html_link_class(self):
        return self.site.classname

    def as_download_link(self, description=""):
        return format_html(
            '<div><a href="{url}" class="primary">Download ({label})</a> {description}</div>',
            url=str(self),
            label=self.download_link_label,
            description="(%s)" % description if description else "",
        )

    @property
    def download_url(self):
        # gives the most suitable URL for actually downloading the item. Override this
        # in cases where the 'master' URL is not a direct download (e.g. scene.org)
        return str(self)

    def get_oembed_url(self, max_width=None, max_height=None):
        if self.oembed_base_url:
            params = {"url": str(self)}
            if self.oembed_add_format_parameter:
                params["format"] = "json"
            if max_width:
                params["maxwidth"] = max_width
            if max_height:
                params["maxheight"] = max_height
            return "%s?%s" % (self.oembed_base_url, urllib.parse.urlencode(params))

    supports_embed_data = False

    link_label = None

    def get_embed_data(self):
        return None


class BaseUrl(AbstractBaseUrl):  # catch-all handler where nothing more specific is found
    site = Site("WWW", classname="website", title_format="%s website", icon_path="images/icons/world.png")

    tests = [
        lambda urlstring, url: urlstring  # always match, return full url
    ]
    canonical_format = "%s"

    @property
    def link_label(self):
        url = urllib.parse.urlparse(self.param)
        hostname = url.hostname.removeprefix("www.") if url.hostname else ""
        return "WWW (%s)" % hostname


def regex_match(pattern, flags=re.IGNORECASE, add_slash=False):
    """
    Build a function that tests a URL against the given regexp, and, if it matches,
    returns the first captured (bracketed) expression from it.
    If add_slash is true, add a trailing slash if it didn't have one already
    """
    regex = re.compile(pattern, flags)

    def match_fn(urlstring, url):
        m = regex.match(urlstring)
        if m:
            result = m.group(1)
            if add_slash and not result.endswith("/"):
                result += "/"
            return result

    return match_fn


def path_regex_match(pattern, flags=re.IGNORECASE):
    """
    Build a function that tests the path portion of a URL against the given regexp,
    and, if it matches, returns the first captured (bracketed) expression from it.
    """
    regex = re.compile(pattern, flags)

    def match_fn(urlstring, url):
        m = regex.match(url.path)
        if m:
            return m.group(1)

    return match_fn


def urldecoded_regex_match(pattern, flags=re.IGNORECASE, add_slash=False):
    """
    Build a function that tests a URL against the given regexp, and, if it matches,
    returns a URL-decoded version of the first captured (bracketed) expression from it.
    If add_slash is true, add a trailing slash if it didn't have one already
    """
    regex = re.compile(pattern, flags)

    def match_fn(urlstring, url):
        # To avoid having to deal with crazy permutations of character encodings, we require urlstring
        # to be passed a unicode string containing pure ASCII, and fail loudly if it isn't. This is
        # _probably_ a safe assumption, because strings should be arriving from (e.g.) Django forms as
        # unicode, and any non-shitty source of URLs (e.g. copy-and-paste from a browser location bar)
        # _should_ take care of URL-encoding non-ASCII characters. If that's not the case, we'll see
        # them fail and decide how to deal with them on a case-by-case basis.
        if not isinstance(urlstring, str):  # pragma: no cover
            # on py3, non-unicode strings will fail regexp matches anyhow, so don't expect to reach this
            raise TypeError("Non-unicode string passed to urldecoded_regex_match: %r" % urlstring)
        urlstring.encode("ascii")  # will fail with UnicodeEncodeError if urlstring contains non-ASCII

        m = regex.match(urlstring)
        if m:
            unquoted_path = urllib.parse.unquote_to_bytes(m.group(1))
            # unquoted_path is now a bytestring consisting of codepoints 0..255 in no
            # particular encoding. Decode this as iso-8859-1 to get a unicode string to go in the
            # database's 'param' field, which preserves those bytes in a way that can be restored
            # later with .encode('iso-8859-1'). (We don't care whether the bytestring is _actually_
            # supposed to be iso-8859-1.)
            result = unquoted_path.decode("iso-8859-1")
            if add_slash and not result.endswith("/"):
                result += "/"
            return result

    return match_fn


def querystring_match(pattern, varname, flags=re.IGNORECASE, othervars={}):
    """
    Build a function that tests a URL against the regexp 'pattern'. If it matches,
    AND all of the query parameters in 'othervars' match, return the query parameter
    named by 'varname'.
    """
    regex = re.compile(pattern, flags)

    def match_fn(urlstring, url):
        if regex.match(urlstring):
            querystring = urllib.parse.parse_qs(url.query)
            try:
                for key, val in othervars.items():
                    if querystring[key][0] != val:
                        return None

                return querystring[varname][0]
            except KeyError:
                return None

    return match_fn


def query_path_match(path, varname, othervars={}, numeric=False):
    def match_fn(urlstring, url):
        if url.path == path:
            query = urllib.parse.parse_qs(url.query)
            try:
                for key, val in othervars.items():
                    if query[key][0] != val:
                        return None

                result = query[varname][0]
            except KeyError:
                return None

            if numeric:
                try:
                    result = int(result)
                except ValueError:
                    return None

            return result

    return match_fn


class UrlPatternConstructor(type):
    def __new__(cls, name, bases, dct):
        pattern = dct.get("pattern")
        if pattern is None:
            # assume we are processing the base UrlPattern class
            pass
        else:
            url = urllib.parse.urlparse(pattern)
            path_placeholder_count = len(re.findall(r"<\w+>", url.path))

            if url.query:
                query_placeholder_count = len(re.findall(r"<\w+>", url.query))
                if not (path_placeholder_count == 0 and query_placeholder_count == 1):
                    raise ImproperlyConfigured(
                        "Invalid pattern '%s': a pattern with a query must have one "
                        "placeholder in the query and nowhere else" % pattern
                    )
                query = urllib.parse.parse_qs(url.query)
                othervars = {}
                for key, [val] in query.items():
                    if val == "<int>":
                        varname = key
                        numeric = True
                    elif val == "<str>" or val == "<slug>":
                        varname = key
                        numeric = False
                    else:
                        othervars[key] = val

                dct["tests"] = [
                    query_path_match(url.path, varname, numeric=numeric, othervars=othervars),
                ]
            else:
                pattern_re = re.escape(url.path.rstrip("/"))
                pattern_re = pattern_re.replace(r"\<int\>", r"(\d+)").replace(r"<int>", r"(\d+)")
                pattern_re = pattern_re.replace(r"\<slug\>", r"([^\/]+)").replace(r"<slug>", r"([^\/]+)")
                pattern_re = pattern_re.replace(r"\<str\>", r"(.+)").replace(r"<str>", r"(.+)")
                dct["tests"] = [
                    path_regex_match(pattern_re),
                ]

            pattern_as_format = re.sub(r"<\w+>", "%s", pattern)
            dct["canonical_format"] = dct["site"].base_url + pattern_as_format

        return super().__new__(cls, name, bases, dct)


class UrlPattern(AbstractBaseUrl, metaclass=UrlPatternConstructor):
    pass


class TwitterAccount(AbstractBaseUrl):
    site = Site("Twitter", url="https://twitter.com/")
    canonical_format = "https://twitter.com/%s"
    tests = [
        regex_match(r"https?://(?:www\.)?twitter\.com/#!/([^/]+)"),
        path_regex_match(r"/([^/]+)"),
    ]


class BlueskyAccount(UrlPattern):
    site = Site("Bluesky", url="https://bsky.app/")
    pattern = "/profile/<slug>"


pouet = Site("Pouët", classname="pouet", url="https://www.pouet.net/")


class SceneidAccount(UrlPattern):
    site = pouet
    pattern = "/user.php?who=<int>"


class PouetGroup(UrlPattern):
    site = pouet
    pattern = "/groups.php?which=<int>"


class PouetProduction(UrlPattern):
    site = pouet
    pattern = "/prod.php?which=<int>"


class PouetBBS(UrlPattern):
    site = pouet
    pattern = "/boards.php?which=<int>"


deepsid = Site(
    "DeepSID",
    url="https://deepsid.chordian.net/",
    icon_path="images/icons/external_sites/deepsid.png",
)


class DeepSIDProfile(AbstractBaseUrl):
    site = deepsid
    canonical_format = "https://deepsid.chordian.net/?file=/MUSICIANS/%s"
    tests = [
        regex_match(r"^https?://deepsid\.chordian\.net/\?file=/?MUSICIANS/([^/]+/[^/.]+)(?!.*\.sid)[\/]?"),
        regex_match(
            r"^https?://deepsid\.chordian\.net/\?file=/_High Voltage SID Collection/MUSICIANS/"
            r"([^/]+/[^/.]+)(?!.*\.sid)[\/]?"
        ),
        regex_match(
            r"^https?://deepsid\.chordian\.net/\?file=/_High%20Voltage%20SID%20Collection/MUSICIANS/"
            r"([^/]+/[^/.]+)(?!.*\.sid)[\/]?"
        ),
    ]


class DeepSIDTrack(AbstractBaseUrl):
    site = deepsid
    canonical_format = "https://deepsid.chordian.net/?file=%s"
    tests = [
        regex_match(r"^https://deepsid\.chordian\.net/\?file=/?([^?]+\.sid(?:&.*)?)$"),
    ]


slengpung = Site("Slengpung", url="http://www.slengpung.com/")


class SlengpungUser(AbstractBaseUrl):
    site = slengpung
    canonical_format = "http://www.slengpung.com/?userid=%s"
    tests = [
        querystring_match(r"https?://(?:www\.)?slengpung\.com/v[\d_]+/show_user\.php", "id"),
        query_path_match("/", "userid"),
    ]


amp = Site("AMP", long_name="Amiga Music Preservation", url="https://amp.dascene.net/")


class AmpAuthor(AbstractBaseUrl):
    site = amp
    canonical_format = "https://amp.dascene.net/composer/%s/"
    tests = [
        path_regex_match(r"/composer/(\d+)/?"),
        query_path_match("/detail.php", "view"),
    ]


class AmpGroup(AbstractBaseUrl):
    site = amp
    canonical_format = "https://amp.dascene.net/composers?filter=%s&type=groupid"
    tests = [
        query_path_match("/composers", "filter", othervars={"type": "groupid"}),
        query_path_match("/newresult.php", "search", othervars={"request": "groupid"}),
    ]


class AmpModule(AbstractBaseUrl):
    site = amp
    canonical_format = "https://amp.dascene.net/module/%s"
    tests = [
        path_regex_match(r"/module/(\d+)/?"),
        query_path_match("/downmod.php", "index"),
        query_path_match("/analyzer2.php", "idx"),
    ]


csdb = Site("CSDb", url="https://csdb.dk/", allowed_hostnames=["csdb.dk", "www.csdb.dk", "noname.c64.org"])


class CsdbScener(AbstractBaseUrl):
    site = csdb
    canonical_format = "https://csdb.dk/scener/?id=%s"
    tests = [
        querystring_match(r"https?://noname\.c64\.org/csdb/scener/(?:index\.php)?", "id"),
        querystring_match(r"https?://(?:www\.)?csdb\.dk/scener/(?:index\.php)?", "id"),
    ]


class CsdbGroup(AbstractBaseUrl):
    site = csdb
    canonical_format = "https://csdb.dk/group/?id=%s"
    tests = [
        querystring_match(r"https?://noname\.c64\.org/csdb/group/(?:index\.php)?", "id"),
        querystring_match(r"https?://(?:www\.)?csdb\.dk/group/(?:index\.php)?", "id"),
    ]


class CsdbRelease(AbstractBaseUrl):
    site = csdb
    canonical_format = "https://csdb.dk/release/?id=%s"
    tests = [
        # need to include the ? in the match so that we don't also match /release/download.php,
        # which is totally different...
        querystring_match(r"https?://noname\.c64\.org/csdb/release/(?:index\.php)?\?", "id"),
        querystring_match(r"https?://(?:www\.)?csdb\.dk/release/(?:index\.php)?\?", "id"),
        querystring_match(r"https?://(?:www\.)?csdb\.dk/(?:index\.php)?\?", "rid"),
    ]


class CsdbMusic(AbstractBaseUrl):
    site = csdb
    link_label = "CSDb (SID)"

    canonical_format = "https://csdb.dk/sid/?id=%s"
    tests = [
        # need to include the ? in the match so that we don't also match /release/download.php,
        # which is totally different...
        querystring_match(r"https?://noname\.c64\.org/csdb/sid/(?:index\.php)?\?", "id"),
        querystring_match(r"https?://(?:www\.)?csdb\.dk/sid/(?:index\.php)?\?", "id"),
    ]


class CsdbBBS(AbstractBaseUrl):
    site = csdb
    canonical_format = "https://csdb.dk/bbs/?id=%s"
    tests = [
        querystring_match(r"https?://noname\.c64\.org/csdb/bbs/(?:index\.php)?", "id"),
        querystring_match(r"https?://(?:www\.)?csdb\.dk/bbs/(?:index\.php)?", "id"),
    ]


nectarine = Site(
    "Nectarine",
    long_name="Nectarine Demoscene Radio",
    url="https://scenestream.net/",
    allowed_hostnames=["scenemusic.net", "www.scenemusic.net", "scenestream.net", "www.scenestream.net"],
)


class NectarineArtist(UrlPattern):
    site = nectarine
    pattern = "/demovibes/artist/<int>/"


class NectarineSong(UrlPattern):
    site = nectarine
    pattern = "/demovibes/song/<int>/"


class NectarineGroup(UrlPattern):
    site = nectarine
    pattern = "/demovibes/group/<int>/"


bitjam = Site("BitJam", url="http://www.bitfellas.org/", icon_path="images/icons/external_sites/bitfellas.png")


class BitjamAuthor(AbstractBaseUrl):
    site = bitjam
    canonical_format = "http://www.bitfellas.org/e107_plugins/radio/radio.php?search&q=%s&type=author&page=1"
    tests = [
        querystring_match(r"https?://(?:www\.)?bitfellas\.org/e107_plugins/radio/radio\.php\?search", "q"),
    ]


class BitjamSong(AbstractBaseUrl):
    site = bitjam
    canonical_format = "http://www.bitfellas.org/e107_plugins/radio/radio.php?info&id=%s"
    tests = [
        querystring_match(r"https?://(?:www\.)?bitfellas\.org/e107_plugins/radio/radio\.php\?info", "id"),
    ]


artcity = Site(
    "ArtCity",
    url="http://artcity.bitfellas.org/",
    allowed_hostnames=["artcity.bitfellas.org"],
    icon_path="images/icons/external_sites/bitfellas.png",
)


class ArtcityArtist(UrlPattern):
    site = artcity
    pattern = "/index.php?a=artist&id=<int>"


class ArtcityImage(UrlPattern):
    site = artcity
    pattern = "/index.php?a=show&id=<int>"


class DeviantartUser(AbstractBaseUrl):
    site = Site("deviantART")
    canonical_format = "http://%s.deviantart.com"
    tests = [
        regex_match(r"https?://(.*)\.deviantart\.com/?"),
    ]


class MobygamesDeveloper(UrlPattern):
    site = Site("MobyGames", url="https://www.mobygames.com/")
    pattern = "/developer/sheet/view/developerId,<int>/"


asciiarena = Site("AsciiArena", url="https://asciiarena.se/")


class AsciiarenaArtist(AbstractBaseUrl):
    site = asciiarena
    canonical_format = "https://asciiarena.se/artist/%s"
    tests = [
        query_path_match("/info_artist.php", "artist"),
        path_regex_match(r"/artist/(.+)"),
    ]


class AsciiarenaCrew(AbstractBaseUrl):
    site = asciiarena
    canonical_format = "https://asciiarena.se/crew/%s"
    tests = [
        query_path_match("/info_crew.php", "crew"),
        path_regex_match(r"/crew/(.+)"),
    ]


class AsciiarenaRelease(UrlPattern):
    site = asciiarena
    canonical_format = "https://asciiarena.se/release/%s"
    tests = [
        query_path_match("/info_release.php", "filename"),
        path_regex_match(r"/release/(.+)"),
    ]


scenesat = Site("SceneSat", long_name="SceneSat Radio", url="https://scenesat.com/")


class ScenesatAct(UrlPattern):
    site = scenesat
    pattern = "/act/<int>"


class ScenesatTrack(UrlPattern):
    site = scenesat
    pattern = "/track/<int>"


zxdemo = Site("ZXdemo", long_name="zxdemo.org", url="https://zxdemo.org/")


class ZxdemoAuthor(UrlPattern):
    site = zxdemo
    pattern = "/author.php?id=<int>"


class ZxdemoItem(UrlPattern):
    site = zxdemo
    pattern = "/item.php?id=<int>"


kestra_bitworld = Site(
    "Kestra BitWorld",
    classname="kestra_bitworld",
    url="https://janeway.exotica.org.uk/",
    allowed_hostnames=["janeway.exotica.org.uk"],
)


class KestraBitworldRelease(UrlPattern):
    site = kestra_bitworld
    pattern = "/release.php?id=<int>"


class KestraBitworldAuthor(UrlPattern):
    site = kestra_bitworld
    pattern = "/author.php?id=<int>"


class KestraBitworldParty(UrlPattern):
    site = kestra_bitworld
    pattern = "/party.php?id=<int>"


class KestraBitworldPartySeries(UrlPattern):
    site = kestra_bitworld
    pattern = "/series.php?id=<int>"


sceneorg = Site("scene.org", classname="sceneorg")


class SceneOrgFile(AbstractBaseUrl):
    site = sceneorg

    # custom test for file_dl.php URLs, of the format:
    # http://www.scene.org/file_dl.php?url=ftp://ftp.scene.org/pub/parties/2009/stream09/in4k/moldtype.zip&id=523700
    file_dl_regex = re.compile(r"https?://(?:www\.)?scene\.org/file_dl\.php", re.I)

    def file_dl_match(urlstring, url):
        if SceneOrgFile.file_dl_regex.match(urlstring):
            # link is a file_dl.php link; extract the inner url, then recursively match on that
            querystring = urllib.parse.parse_qs(url.query)
            try:
                inner_url_string = querystring["url"][0]
                inner_url = urllib.parse.urlparse(inner_url_string)
                return SceneOrgFile.extract_param(inner_url_string, inner_url)
            except KeyError:
                return None

    tests = [
        file_dl_match,
        querystring_match(r"https?://(?:www\.)?scene\.org/file\.php", "file"),
        urldecoded_regex_match(r"https?://files\.scene\.org/view(/.*)"),
        urldecoded_regex_match(r"https?://files\.scene\.org/get\:\w+\-\w+(/.*)"),
        urldecoded_regex_match(r"https?://files\.scene\.org/get(/.*)"),
        urldecoded_regex_match(r"https?://archive\.scene\.org/pub(/.*)"),
        urldecoded_regex_match(r"ftp://(?:ftp\.)?(?:nl\.)?scene\.org/pub(/.*)"),
        urldecoded_regex_match(r"ftp://(?:ftp\.)?(?:nl\.)?scene\.org(/mirrors/.*)"),
        urldecoded_regex_match(r"ftp://ftp\.no\.scene\.org/scene\.org(/.*)"),
        urldecoded_regex_match(r"https?://ftp\.scene\.org/pub(/.*)"),
        urldecoded_regex_match(r"https?://http\.no\.scene\.org/scene\.org(/.*)"),
        urldecoded_regex_match(r"ftp://ftp\.jp\.scene\.org/pub/demos/scene(/.*)"),
        urldecoded_regex_match(r"ftp://ftp\.jp\.scene\.org/pub/scene(/.*)"),
        urldecoded_regex_match(r"ftp://ftp\.de\.scene\.org/pub(/.*)"),
        urldecoded_regex_match(r"https?://(?:http\.)?de\.scene\.org/pub(/.*)"),
        urldecoded_regex_match(r"ftp://ftp\.us\.scene\.org/pub/scene.org(/.*)"),
        urldecoded_regex_match(r"ftp://ftp\.us\.scene\.org/scene.org(/.*)"),
        urldecoded_regex_match(r"https?://http\.us\.scene\.org/pub/scene.org(/.*)"),
        urldecoded_regex_match(r"https?://http\.fr\.scene\.org(/.*)"),
        urldecoded_regex_match(r"ftp://ftp\.hu\.scene\.org/mirrors/scene.org(/.*)"),
        urldecoded_regex_match(r"https?://http\.hu\.scene\.org(/.*)"),
        urldecoded_regex_match(r"ftp://ftp\.pl\.scene\.org/pub/demos(/.*)"),
        urldecoded_regex_match(r"https?://http\.pl\.scene\.org/pub/demos(/.*)"),
        urldecoded_regex_match(r"ftp://ftp\.ua\.scene\.org/pub/mirrors/sceneorg(/.*)"),
        urldecoded_regex_match(r"http://mirror\.scenesat\.com/scene\.org(/.*)"),
    ]

    @property
    def info_url(self):
        return "https://files.scene.org/view%s" % urllib.parse.quote(self.param.encode("iso-8859-1"))

    @property
    def auto_mirror_url(self):
        return "https://files.scene.org/get%s" % urllib.parse.quote(self.param.encode("iso-8859-1"))

    def __str__(self):
        return self.info_url

    @property
    def nl_url(self):
        return "ftp://ftp.scene.org/pub%s" % urllib.parse.quote(self.param.encode("iso-8859-1"))

    @property
    def nl_http_url(self):
        return "http://archive.scene.org/pub%s" % urllib.parse.quote(self.param.encode("iso-8859-1"))

    @property
    def nl_https_url(self):
        return "https://archive.scene.org/pub%s" % urllib.parse.quote(self.param.encode("iso-8859-1"))

    @property
    def download_url(self):
        return self.nl_url

    def as_download_link(self, description=""):
        return format_html(
            """
                <div>
                    <a href="{url}" class="primary">Download (scene.org)</a> -
                    <a href="{info_url}" class="secondary">file info</a>
                    {description}
                </div>
            """,
            url=self.auto_mirror_url,
            info_url=self.info_url,
            description="(%s)" % description if description else "",
        )


class AmigascneFile(AbstractBaseUrl):
    site = Site("amigascne.org", classname="amigascne")
    canonical_format = "http://ftp.amigascne.org/pub/amiga%s"
    tests = [
        regex_match(r"(?:http|ftp|https)://(?:\w+\@)?(?:ftp\.)?amigascne\.org/pub/amiga(/.*)"),
        regex_match(r"ftp://ftp\.(?:nl\.)?scene\.org/mirrors/amigascne(/.*)"),
        regex_match(r"ftp://ftp\.(?:nl\.)?scene\.org/pub/mirrors/amigascne(/.*)"),
        regex_match(r"ftp://ftp\.de\.scene\.org/pub/mirrors/amigascne(/.*)"),
        regex_match(r"https?://(?:http\.)?de\.scene\.org/pub/mirrors/amigascne(/.*)"),
        regex_match(r"ftp://ftp\.us\.scene\.org/pub/scene.org/mirrors/amigascne(/.*)"),
        regex_match(r"ftp://ftp\.us\.scene\.org/scene.org/mirrors/amigascne(/.*)"),
        regex_match(r"https?://http\.us\.scene\.org/pub/scene.org/mirrors/amigascne(/.*)"),
    ]

    @property
    def mirror_links(self):
        links = [
            format_html('<li><a href="{}" class="country country_nl">nl</a></li>', self.nl_url),
            format_html('<li><a href="{}" class="country country_us">us</a></li>', self.us_http_url),
        ]

        return links

    @property
    def nl_url(self):
        return "https://archive.scene.org/pub/mirrors/amigascne%s" % self.param

    @property
    def us_http_url(self):
        return "http://http.us.scene.org/pub/scene.org/mirrors/amigascne%s" % self.param

    def as_download_link(self, description=""):
        return format_html(
            """
                <div><a href="{url}" class="primary">Download from amigascne.org</a> {description}</div>
                <div class="secondary">mirrors: <ul class="download_mirrors">{mirrors_html}</ul></div>
            """,
            url=str(self),
            description="(%s)" % description if description else "",
            mirrors_html=mark_safe(" ".join(self.mirror_links)),
        )


class PaduaOrgFile(AbstractBaseUrl):
    site = Site("padua.org", long_name="ftp.padua.org", classname="padua")
    canonical_format = "ftp://ftp.padua.org/pub/c64%s"
    tests = [
        regex_match(r"ftp://ftp\.padua\.org/pub/c64(/.*)"),
        regex_match(r"ftp://ftp\.(?:nl\.)?scene\.org/mirrors/padua(/.*)"),
        regex_match(r"ftp://ftp\.(?:nl\.)?scene\.org/pub/mirrors/padua(/.*)"),
        regex_match(r"ftp://ftp\.de\.scene\.org/pub/mirrors/padua(/.*)"),
        regex_match(r"https?://(?:http\.)?de\.scene\.org/pub/mirrors/padua(/.*)"),
        regex_match(r"ftp://ftp\.us\.scene\.org/pub/scene.org/mirrors/padua(/.*)"),
        regex_match(r"ftp://ftp\.us\.scene\.org/scene.org/mirrors/padua(/.*)"),
        regex_match(r"https?://http\.us\.scene\.org/pub/scene.org/mirrors/padua(/.*)"),
    ]

    @property
    def mirror_links(self):
        links = [
            format_html('<li><a href="{}" class="country country_nl">nl</a></li>', self.nl_url),
            format_html('<li><a href="{}" class="country country_us">us</a></li>', self.us_http_url),
        ]

        return links

    @property
    def nl_url(self):
        return "https://archive.scene.org/pub/mirrors/padua%s" % self.param

    @property
    def us_http_url(self):
        return "http://http.us.scene.org/pub/scene.org/mirrors/padua%s" % self.param

    def as_download_link(self, description=""):
        return format_html(
            """
                <div><a href="{url}" class="primary">Download from padua.org</a> {description}</div>
                <div class="secondary">mirrors: <ul class="download_mirrors">{mirrors_html}</ul></div>
            """,
            url=str(self),
            description="(%s)" % description if description else "",
            mirrors_html=mark_safe(" ".join(self.mirror_links)),
        )


class ModlandFile(AbstractBaseUrl):
    site = Site("Modland")
    canonical_format = "https://ftp.modland.com%s"

    # need to fiddle querystring_match to prepend a slash to the matched query param
    def exotica_querystring_match():
        inner_fn = querystring_match(r"https?://files.exotica.org.uk/modland/\?", "file")

        def wrapped_fn(*args):
            result = inner_fn(*args)
            if result is None:
                return None
            else:
                return "/" + result

        return wrapped_fn

    tests = [
        regex_match(r"(?:ftp|http|https)://(?:ftp\.)?modland\.com(/.*)"),
        regex_match(r"(?:ftp|http|https)://modland\.ziphoid\.com(/.*)"),
        regex_match(r"ftp://hangar18\.exotica\.org\.uk/modland(/.*)"),
        regex_match(r"ftp://aero.exotica.org.uk/pub/mirrors/modland(/.*)"),
        regex_match(r"ftp://ftp\.amigascne\.org/mirrors/ftp\.modland\.com(/.*)"),
        regex_match(r"ftp://ftp\.rave\.ca(/.*)"),
        regex_match(r"ftp://modland\.mindkiller\.com/modland(/.*)"),
        regex_match(r"https?://modland\.antarctica\.no(/.*)"),
        exotica_querystring_match(),
    ]

    @property
    def mirror_links(self):
        links = [
            format_html('<li><a href="{}" class="country country_uk">uk</a></li>', self.uk_url),
            format_html('<li><a href="{}" class="country country_se">se</a></li>', self.se_url),
            format_html('<li><a href="{}" class="country country_us">us</a></li>', self.us_url),
            # format_html('<li><a href="{}" class="country country_ca">ca</a></li>', self.ca_url),
            format_html('<li><a href="{}" class="country country_no">no</a></li>', self.no_url),
        ]

        return links

    @property
    def uk_url(self):
        return "ftp://hangar18.exotica.org.uk/modland%s" % self.param

    @property
    def se_url(self):
        return "https://modland.ziphoid.com%s" % self.param

    @property
    def us_url(self):
        return "http://ftp.amigascne.org/mirrors/ftp.modland.com%s" % self.param

    # @property
    # def ca_url(self):
    #     return "ftp://ftp.rave.ca%s" % self.param

    @property
    def no_url(self):
        return "http://modland.antarctica.no%s" % self.param

    def as_download_link(self, description=""):
        return format_html(
            """
                <div><a href="{url}" class="primary">Download from Modland</a> {description}</div>
                <div class="secondary">mirrors: <ul class="download_mirrors">{mirrors_html}</ul></div>
            """,
            url=str(self),
            description="(%s)" % description if description else "",
            mirrors_html=mark_safe(" ".join(self.mirror_links)),
        )


fujiology = Site(
    "Fujiology",
    long_name="the Fujiology archive",
    url="https://fujiology.org/",
    allowed_schemes=["https", "ftp"],
    allowed_hostnames=[
        "fujiology.org",
        "www.fujiology.org",
        "ftp.untergrund.net",
        "fujiology.untergrund.net",
        "untergrund.net",
    ],
)


class FujiologyFile(AbstractBaseUrl):
    site = fujiology
    canonical_format = "https://fujiology.org%s"
    tests = [
        regex_match(r"https://(?:www\.)?fujiology\.org(/.*)"),
        regex_match(r"(?:https|ftp)://(?:fujiology\.|ftp\.)?untergrund\.net/users/ltk_tscc/fujiology(/.*)"),
        path_regex_match(r"/users/ltk_tscc/fujiology(/.*)"),
    ]
    download_link_label = "fujiology.org"


class FujiologyFolder(AbstractBaseUrl):
    site = fujiology
    canonical_format = "https://fujiology.org%s"
    tests = [
        regex_match(r"https://(?:www\.)?fujiology\.org(/.*)", add_slash=True),
        regex_match(
            r"(?:https|ftp)://(?:fujiology\.|ftp\.)?untergrund\.net/users/ltk_tscc/fujiology(/.*)", add_slash=True
        ),
    ]


class UntergrundFile(AbstractBaseUrl):
    site = Site(
        "untergrund.net",
        classname="untergrund",
        url="https://ftp.untergrund.net/",
        allowed_schemes=["https", "ftp"],
        allowed_hostnames=["ftp.untergrund.net", "untergrund.net"],
    )
    canonical_format = "https://ftp.untergrund.net%s"
    tests = [
        path_regex_match(r"(/.*)"),
    ]


demopartynet = Site(
    "demoparty.net",
    classname="demoparty_net",
    url="https://www.demoparty.net/",
    icon_path="images/icons/external_sites/demopartynet.png",
)


class DemopartyNetParty(UrlPattern):
    site = demopartynet
    canonical_format = "https://www.demoparty.net/%s"
    tests = [
        path_regex_match(r"/([^\/]+/[^\/]+)"),
    ]


class DemopartyNetUser(UrlPattern):
    site = demopartynet
    pattern = "/users/<slug>"


class DemopartyNetPartySeries(UrlPattern):
    site = demopartynet
    pattern = "/<slug>"


class PartyWikiParty(UrlPattern):
    site = Site(
        "PartyWiki",
        classname="partywiki",
        url="https://party.darklite.org/",
        icon_path="images/icons/external_sites/partywiki.png",
    )
    pattern = "/<slug>/"


class LanyrdEvent(AbstractBaseUrl):
    site = Site("Lanyrd", url="http://lanyrd.com/")
    canonical_format = "http://lanyrd.com/%s/"
    tests = [
        path_regex_match(r"/(\d+/[^/]+)"),
    ]


class SlengpungParty(AbstractBaseUrl):
    site = slengpung
    canonical_format = "http://www.slengpung.com/?eventid=%s"
    tests = [
        querystring_match(r"https?://(?:www\.)?slengpung\.com/v[\d_]+/parties\.php", "id"),
        query_path_match("/", "eventid"),
    ]


class PouetParty(AbstractBaseUrl):
    site = pouet

    def match_pouet_party(urlstring, url):
        regex = re.compile(r"https?://(?:www\.)?pouet\.net/party\.php", re.I)
        if regex.match(urlstring):
            querystring = urllib.parse.parse_qs(url.query)
            try:
                return "%s/%s" % (querystring["which"][0], querystring["when"][0])
            except KeyError:
                return None

    tests = [match_pouet_party]

    def __str__(self):
        (id, year) = self.param.split("/")
        return "https://www.pouet.net/party.php?which=%s&when=%s" % (id, year)


class PouetPartySeries(AbstractBaseUrl):
    site = pouet
    canonical_format = "https://www.pouet.net/party.php?which=%s"
    tests = [
        querystring_match(r"https?://(?:www\.)?pouet\.net/party\.php", "which"),
    ]


class CsdbEvent(AbstractBaseUrl):
    site = csdb
    canonical_format = "https://csdb.dk/event/?id=%s"
    tests = [
        querystring_match(r"https?://noname\.c64\.org/csdb/event/", "id"),
        querystring_match(r"https?://(?:www\.)?csdb\.dk/event/", "id"),
    ]


class BreaksAmigaParty(UrlPattern):
    site = Site("Break's Amiga Collection", classname="breaks_amiga", url="http://arabuusimiehet.com/")
    pattern = "/break/amiga/index.php?mode=party&partyid=<int>"


class SceneOrgFolder(AbstractBaseUrl):
    site = sceneorg
    tests = [
        urldecoded_regex_match(r"https?://files\.scene\.org/browse(/.*)", add_slash=True),
        querystring_match(r"https?://(?:www\.)?scene\.org/dir\.php", "dir"),
        urldecoded_regex_match(r"ftp://ftp\.(?:nl\.)?scene\.org/pub(/.*)", add_slash=True),
        urldecoded_regex_match(r"ftp://ftp\.(?:nl\.)?scene\.org(/mirrors/.*)", add_slash=True),
        urldecoded_regex_match(r"ftp://ftp\.no\.scene\.org/scene\.org(/.*)", add_slash=True),
        urldecoded_regex_match(r"ftp://ftp\.jp\.scene\.org/pub/demos/scene(/.*)", add_slash=True),
        urldecoded_regex_match(r"ftp://ftp\.jp\.scene\.org/pub/scene(/.*)", add_slash=True),
        urldecoded_regex_match(r"ftp://ftp\.de\.scene\.org/pub(/.*)", add_slash=True),
        urldecoded_regex_match(r"https?://(?:http\.)?de\.scene\.org/pub(/.*)", add_slash=True),
        urldecoded_regex_match(r"ftp://ftp\.us\.scene\.org/pub/scene.org(/.*)", add_slash=True),
        urldecoded_regex_match(r"ftp://ftp\.us\.scene\.org/scene.org(/.*)", add_slash=True),
        urldecoded_regex_match(r"https?://http\.us\.scene\.org/pub/scene.org(/.*)", add_slash=True),
        urldecoded_regex_match(r"https?://http\.fr\.scene\.org(/.*)", add_slash=True),
        urldecoded_regex_match(r"ftp://ftp\.pl\.scene\.org/pub/demos(/.*)", add_slash=True),
        urldecoded_regex_match(r"https?://http\.pl\.scene\.org/pub/demos(/.*)", add_slash=True),
    ]

    def __str__(self):
        return "https://files.scene.org/browse%s" % urllib.parse.quote(self.param.encode("iso-8859-1"))


class ZxdemoParty(UrlPattern):
    site = zxdemo
    pattern = "/party.php?id=<int>"


youtube = Site("YouTube")


class YoutubeVideo(AbstractBaseUrl):
    site = youtube

    def match_long_url(urlstring, url):
        regex = re.compile(r"https?://(?:www\.)?youtube\.com/watch\?", re.I)
        if regex.match(urlstring):
            querystring = urllib.parse.parse_qs(url.query)
            try:
                video_id = querystring["v"][0]
                if not re.fullmatch(r"[\w\-\_]+", video_id):
                    return None

                if "t" in querystring:
                    return "%s/%s" % (video_id, querystring["t"][0])
                else:
                    return video_id
            except KeyError:
                return None

    def match_embed_url(urlstring, url):
        regex = re.compile(r"https?://(?:www\.)?youtube\.com/embed/([\w\-\_]+)", re.I)
        m = regex.match(urlstring)
        if m:
            v = m.group(1)
            querystring = urllib.parse.parse_qs(url.query)
            if "start" in querystring:
                return "%s/%s" % (v, querystring["start"][0])
            else:
                return v

    def match_short_url(urlstring, url):
        regex = re.compile(r"https?://(?:www\.)?youtu\.be/([\w\-\_]+)", re.I)
        m = regex.match(urlstring)
        if m:
            v = m.group(1)
            querystring = urllib.parse.parse_qs(url.query)
            if "t" in querystring:
                return "%s/%s" % (v, querystring["t"][0])
            else:
                return v

    tests = [
        match_long_url,
        match_embed_url,
        match_short_url,
    ]
    is_streaming_video = True

    oembed_base_url = "https://www.youtube.com/oembed"
    oembed_add_format_parameter = True

    supports_embed_data = True

    def __str__(self):
        if "/" in self.param:
            (id, timestamp) = self.param.split("/")
            return "https://www.youtube.com/watch?v=%s&t=%s" % (id, timestamp)
        else:
            return "https://www.youtube.com/watch?v=%s" % self.param

    def get_embed_data(self, oembed_only=False):
        embed_data = {}

        if not oembed_only:
            url = str(self)
            response = urllib.request.urlopen(url)
            response_data = response.read()
            response.close()
            soup = BeautifulSoup(response_data, features="html.parser")
            embed_data["video_width"] = int(soup.find("meta", {"property": "og:video:width"})["content"])
            embed_data["video_height"] = int(soup.find("meta", {"property": "og:video:height"})["content"])

        oembed_thumbnail_url = self.get_oembed_url(max_width=400, max_height=300)
        response = urllib.request.urlopen(oembed_thumbnail_url)
        response_data = response.read()
        response.close()
        oembed_data = json.loads(response_data)
        embed_data["thumbnail_url"] = oembed_data["thumbnail_url"]
        embed_data["thumbnail_width"] = oembed_data["thumbnail_width"]
        embed_data["thumbnail_height"] = oembed_data["thumbnail_height"]

        return embed_data

    def get_embed_html(self, width, height, autoplay=True):
        if "/" in self.param:
            (id, timestamp) = self.param.split("/")

            # timestamps given in the format 1m30s need to be converted to just seconds,
            # because fuck you that's why
            m = re.match(r"(\d+)m(\d+)", timestamp)
            if m:
                (minutes, seconds) = m.groups()
                timestamp = int(minutes) * 60 + int(seconds)

            embed_url = "https://www.youtube.com/embed/%s?start=%s" % (id, timestamp)
            if autoplay:
                embed_url += "&autoplay=1"
        else:
            embed_url = "https://www.youtube.com/embed/%s" % self.param
            if autoplay:
                embed_url += "?autoplay=1"
        return format_html(
            """<iframe width="{}" height="{}" src="{}" frameborder="0" allowfullscreen></iframe>""",
            width,
            height,
            embed_url,
        )


class YoutubeUser(AbstractBaseUrl):
    site = youtube
    canonical_format = "https://www.youtube.com/@%s"
    tests = [
        regex_match(r"https?://(?:www\.)?youtube\.com/@([^\/\?]+)"),
        regex_match(r"https?://(?:www\.)?youtube\.com/user/([^\/\?]+)"),
    ]


class YoutubeChannel(AbstractBaseUrl):
    site = youtube
    canonical_format = "https://www.youtube.com/channel/%s"
    tests = [
        regex_match(r"https?://(?:www\.)?youtube\.com/channel/([^\/\?]+)"),
    ]


vimeo = Site("Vimeo", url="https://vimeo.com/")


class VimeoVideo(UrlPattern):
    site = vimeo
    pattern = "/<int>"
    is_streaming_video = True

    oembed_base_url = "https://vimeo.com/api/oembed.json"
    oembed_add_format_parameter = False

    supports_embed_data = True

    def get_embed_data(self):
        embed_data = {}

        oembed_thumbnail_url = self.get_oembed_url(max_width=400, max_height=300)
        response = urllib.request.urlopen(oembed_thumbnail_url)
        response_data = response.read()
        response.close()
        oembed_data = json.loads(response_data)
        embed_data["thumbnail_url"] = oembed_data["thumbnail_url"]
        embed_data["thumbnail_width"] = oembed_data["thumbnail_width"]
        embed_data["thumbnail_height"] = oembed_data["thumbnail_height"]

        oembed_url = self.get_oembed_url()
        response = urllib.request.urlopen(oembed_url)
        response_data = response.read()
        response.close()
        oembed_data = json.loads(response_data)
        embed_data["video_width"] = oembed_data["width"]
        embed_data["video_height"] = oembed_data["height"]

        return embed_data

    def get_embed_html(self, width, height, autoplay=True):
        embed_url = "https://player.vimeo.com/video/%s" % self.param
        if autoplay:
            embed_url += "?autoplay=1"
        return format_html(
            '<iframe width="{}" height="{}" src="{}" frameborder="0" webkitallowfullscreen '
            "mozallowfullscreen allowfullscreen></iframe>",
            width,
            height,
            embed_url,
        )


class VimeoUser(AbstractBaseUrl):
    site = vimeo
    canonical_format = "https://vimeo.com/%s"
    tests = [
        path_regex_match(r"/([\w-]+)/?$"),
    ]


cables = Site("Cables", url="https://cables.gl/", icon_path="images/icons/external_sites/cables.png")


class CablesUser(UrlPattern):
    site = cables
    pattern = "/user/<slug>"


class CablesProd(UrlPattern):
    site = cables
    pattern = "/p/<slug>"


class TelnetLink(AbstractBaseUrl):
    site = Site(
        "Telnet",
        classname="telnet",
        title_format="Telnet link for %s",
        icon_path="images/icons/external_sites/telnet.png",
        allowed_schemes=["telnet"],
    )
    canonical_format = "telnet://%s"
    tests = [
        regex_match(r"telnet://(.*)"),
    ]


class SSHLink(AbstractBaseUrl):
    site = Site(
        "SSH",
        classname="ssh",
        title_format="SSH link for %s",
        icon_path="images/icons/external_sites/telnet.png",
        allowed_schemes=["ssh"],
    )
    canonical_format = "ssh://%s"
    tests = [
        regex_match(r"ssh://(.*)"),
    ]


class EmailLink(AbstractBaseUrl):
    site = Site(
        "Email",
        classname="email",
        title_format="Email link for %s",
        icon_path="images/icons/external_sites/email.png",
        allowed_schemes=["mailto"],
    )
    canonical_format = "mailto:%s"
    tests = [
        regex_match(r"mailto:(.*)"),
    ]


class DemosceneTvVideo(AbstractBaseUrl):
    site = Site("Demoscene.tv", classname="demoscene_tv", url="http://demoscene.tv/")
    canonical_format = "http://demoscene.tv/page.php?id=172&vsmaction=view_prod&id_prod=%s"
    tests = [
        query_path_match("/prod.php", "id_prod"),
        query_path_match("/page.php", "id_prod", othervars={"id": "172", "vsmaction": "view_prod"}),
    ]
    is_streaming_video = True


class CappedVideo(AbstractBaseUrl):
    site = Site("Capped.TV", classname="capped", url="http://capped.tv/")
    canonical_format = "http://capped.tv/%s"
    tests = [
        query_path_match("/playeralt.php", "vid"),
        path_regex_match(r"/([-_\w]+)$"),
    ]
    is_streaming_video = True


class DhsVideoDbVideo(UrlPattern):
    site = Site("DHS VideoDB", classname="dhs_videodb", url="http://dhs.nu/")
    pattern = "/video.php?ID=<int>"


class FacebookPage(UrlPattern):
    site = Site("Facebook", url="https://www.facebook.com/")
    pattern = "/<str>"


googleplus = Site(
    "Google+", classname="googleplus", url="https://plus.google.com/", allowed_hostnames=["plus.google.com"]
)


class GooglePlusPage(UrlPattern):
    site = googleplus
    pattern = "/<int>/"


class GooglePlusEvent(UrlPattern):
    site = googleplus
    pattern = "/u/0/events/<slug>"


soundcloud = Site("SoundCloud", url="https://soundcloud.com/")


class SoundcloudUser(UrlPattern):
    site = soundcloud
    pattern = "/<slug>/"


hearthis = Site("hearthis.at", classname="hearthis", url="https://hearthis.at/")


class HearthisUser(UrlPattern):
    site = hearthis
    pattern = "/<slug>/"


class SoundcloudTrack(AbstractBaseUrl):
    site = soundcloud
    canonical_format = "https://soundcloud.com/%s"
    tests = [
        path_regex_match(r"/([^\/]+/[^\/]+)"),
    ]


class HearthisTrack(AbstractBaseUrl):
    site = hearthis
    canonical_format = "https://hearthis.at/%s"
    tests = [
        path_regex_match(r"/([^\/]+/[^\/]+)"),
    ]


c64ch = Site(
    "C64.CH",
    url="https://c64.ch/",
    allowed_hostnames=["c64.ch", "www.c64.ch"],
    icon_path="images/icons/external_sites/c64ch.png",
)


class C64chProduction(UrlPattern):
    site = c64ch
    pattern = "/productions/<int>"


class C64chParty(UrlPattern):
    site = c64ch
    pattern = "/parties/<int>"


class C64chGroup(UrlPattern):
    site = c64ch
    pattern = "/groups/<int>"


class C64chScener(UrlPattern):
    site = c64ch
    pattern = "/sceners/<int>"


discogs = Site("Discogs", url="https://www.discogs.com/")


class DiscogsArtist(UrlPattern):
    site = discogs
    pattern = "/artist/<str>"


class DiscogsLabel(UrlPattern):
    site = discogs
    pattern = "/label/<str>"


class DiscogsRelease(AbstractBaseUrl):
    site = discogs

    def match_discogs_release(urlstring, url):
        regex = re.compile(r"/([^\/]+)/release/(\d+)", re.I)
        match = regex.match(url.path)
        if match:
            slug, id = match.groups()
            return "%s/%s" % (id, slug)

    tests = [match_discogs_release]

    def __str__(self):
        (id, slug) = self.param.split("/")
        return "http://www.discogs.com/%s/release/%s" % (slug, id)


modarchive = Site("ModArchive", long_name="The Mod Archive")


class ModarchiveMember(AbstractBaseUrl):
    site = modarchive
    canonical_format = "https://modarchive.org/member.php?%s"
    tests = [
        regex_match(r"https?://(?:www\.)?modarchive\.org/member\.php\?(\d+)"),
        querystring_match(
            r"https?://(?:www\.)?modarchive\.org/index\.php", "query", othervars={"request": "view_profile"}
        ),
    ]


class ModarchiveModule(AbstractBaseUrl):
    site = modarchive
    canonical_format = "https://modarchive.org/module.php?%s"
    tests = [
        regex_match(r"https?://(?:www\.|lite\.)?modarchive\.org/module\.php\?(\d+)"),
        querystring_match(
            r"https?://(?:www\.|lite\.)?modarchive\.org/index\.php", "query", othervars={"request": "view_by_moduleid"}
        ),
        querystring_match(r"https?://(?:www\.|lite\.)?modarchive\.org/data/downloads\.php", "moduleid"),
        querystring_match(r"https?://api.modarchive\.org/downloads\.php", "moduleid"),
    ]


class WikipediaPage(AbstractBaseUrl):
    site = Site("Wikipedia")
    canonical_format = "%s"  # entire URL is stored as parameter, to cover all language domains
    tests = [
        regex_match(r"(https?://\w+\.wikipedia\.org/.*)"),
    ]


class SpeccyWikiPage(UrlPattern):
    site = Site("SpeccyWiki", url="http://speccy.info/")
    pattern = "/<str>"


class AtarimaniaPage(UrlPattern):
    site = Site("Atarimania", url="http://www.atarimania.com/")
    pattern = "/games/<slug>"


pushnpop = Site("Push'n'Pop", classname="pushnpop", url="http://pushnpop.net/")


class PushnpopProduction(UrlPattern):
    site = pushnpop
    pattern = "/prod-<int>.html"


class PushnpopParty(UrlPattern):
    site = pushnpop
    pattern = "/parties-<int>.html"


class PushnpopGroup(UrlPattern):
    site = pushnpop
    pattern = "/group-<int>.html"


class PushnpopProfile(UrlPattern):
    site = pushnpop
    pattern = "/profile-<int>.html"


zxart = Site("ZXArt", url="https://zxart.ee/")


class ZxArtAuthor(AbstractBaseUrl):
    site = zxart
    canonical_format = "https://zxart.ee/eng/authors/%s/"
    tests = [
        path_regex_match(r"/eng/authors/([^\/]+/[^\/]+)(/qid:\d+)?/?"),
        path_regex_match(r"/rus/avtory/([^\/]+/[^\/]+)(/qid:\d+)?/?"),
        path_regex_match(r"/spa/autores/([^\/]+/[^\/]+)(/qid:\d+)?/?"),
    ]


class ZxArtGroup(AbstractBaseUrl):
    site = zxart
    canonical_format = "https://zxart.ee/eng/groups/%s/"
    tests = [
        path_regex_match(r"/eng/groups/([^\/]+/[^\/]+)(/qid:\d+)?/?"),
        path_regex_match(r"/rus/gruppy/([^\/]+/[^\/]+)(/qid:\d+)?/?"),
        path_regex_match(r"/spa/grupos/([^\/]+/[^\/]+)(/qid:\d+)?/?"),
    ]


class ZxArtProduction(AbstractBaseUrl):
    site = zxart
    canonical_format = "https://zxart.ee/eng/authors/%s/"
    tests = [
        path_regex_match(r"/eng/authors/([^\/]+/[^\/]+/[^\/]+)/?"),
        path_regex_match(r"/rus/avtory/([^\/]+/[^\/]+/[^\/]+)/?"),
        path_regex_match(r"/spa/autores/([^\/]+/[^\/]+/[^\/]+)/?"),
        path_regex_match(r"/eng/graphics/authors/([^\/]+/[^\/]+/[^\/]+)/?"),
        path_regex_match(r"/rus/grafika/avtory/([^\/]+/[^\/]+/[^\/]+)/?"),
        path_regex_match(r"/eng/music/authors/([^\/]+/[^\/]+/[^\/]+)/?"),
        path_regex_match(r"/rus/muzyka/avtory/([^\/]+/[^\/]+/[^\/]+)/?"),
    ]


class ZxArtPicture(AbstractBaseUrl):
    site = zxart
    canonical_format = "https://zxart.ee/eng/authors/%s/"
    # empty list so that no URLs match - all new URLs should map to ZxArtProduction
    tests = []


class ZxArtMusic(AbstractBaseUrl):
    site = zxart
    canonical_format = "https://zxart.ee/eng/authors/%s/"
    # empty list so that no URLs match - all new URLs should map to ZxArtProduction
    tests = []


class ZxArtParty(AbstractBaseUrl):
    site = zxart
    canonical_format = "https://zxart.ee/eng/parties/%s/"
    tests = [
        path_regex_match(r"/eng/parties/([^\/]+/[^\/]+)/?"),
        path_regex_match(r"/rus/pati/([^\/]+/[^\/]+)/?"),
        path_regex_match(r"/spa/parties/([^\/]+/[^\/]+)/?"),
        path_regex_match(r"/eng/graphics/parties/([^\/]+/[^\/]+)/?"),
        path_regex_match(r"/rus/grafika/pati/([^\/]+/[^\/]+)/?"),
    ]


hall_of_light = Site(
    "Hall Of Light",
    classname="hall_of_light",
    url="http://hol.abime.net/",
    allowed_hostnames=["hol.abime.net"],
    icon_path="images/icons/external_sites/halloflight.png",
)


class HallOfLightGame(UrlPattern):
    site = hall_of_light
    pattern = "/<int>"


class HallOfLightArtist(UrlPattern):
    site = hall_of_light
    pattern = "/hol_search.php?N_ref_artist=<int>"


spotify = Site("Spotify", url="https://play.spotify.com/", allowed_hostnames=["open.spotify.com", "play.spotify.com"])


class SpotifyArtist(UrlPattern):
    site = spotify
    pattern = "/artist/<slug>"


class SpotifyTrack(UrlPattern):
    site = spotify
    pattern = "/track/<slug>"


github = Site("GitHub", url="https://github.com/", allowed_hostnames=["github.com"])


class GithubAccount(AbstractBaseUrl):
    site = github
    canonical_format = "https://github.com/%s"
    tests = [
        path_regex_match(r"/([^\/]+)/?$"),
    ]


class GithubRepo(AbstractBaseUrl):
    site = github
    canonical_format = "https://github.com/%s"
    tests = [
        path_regex_match(r"/([^\/]+/[^\/]+)/?$"),
    ]


class GithubDirectory(AbstractBaseUrl):
    site = github

    def __str__(self):
        params = self.param.split("/")
        user, repo = params[0:2]
        dirs = "/".join(params[2:])
        return "http://github.com/%s/%s/tree/%s" % (user, repo, dirs)

    regex = re.compile(r"/([^\/]+)/([^\/]+)/tree/(.+)$", re.I)

    def github_dir_match(urlstring, url):
        m = GithubDirectory.regex.match(url.path)
        if m:
            return "%s/%s/%s" % (m.group(1), m.group(2), m.group(3))

    tests = [
        github_dir_match,
    ]


class InternetArchivePage(AbstractBaseUrl):
    site = Site(
        "Internet Archive",
        long_name="the Internet Archive",
        classname="internetarchive",
        url="https://archive.org/",
        icon_path="images/icons/external_sites/archive_org.png",
    )
    canonical_format = "https://archive.org/details/%s"
    tests = [
        # keep as regex_match in case we need to match an anchor fragment in addition to the path
        regex_match(r"https?://(?:www\.)?archive.org/details/(.+)"),
    ]


class WaybackMachinePage(AbstractBaseUrl):
    site = Site(
        "Wayback Machine",
        long_name="the Wayback Machine",
        classname="waybackmachine",
        url="https://web.archive.org/",
        icon_path="images/icons/external_sites/wayback.png",
    )
    canonical_format = "https://web.archive.org/web/%s"
    tests = [
        # keep as regex_match in case we need to match an anchor fragment in addition to the path
        regex_match(r"https?://web\.archive.org/web/(.+)"),
    ]


class StonishDisk(AbstractBaseUrl):
    site = Site("Stonish", url="http://stonish.net/")
    canonical_format = "http://stonish.net/%s"
    tests = [
        # keep as regex_match to preserve the anchor fragment
        regex_match(r"https?://(?:www\.)?stonish\.net/([\w\-]+\#st\d+)"),
    ]


class DosDemosVideo(UrlPattern):
    site = Site(
        "DosDemos.com",
        url="https://dosdemos.com/",
        icon_path="images/icons/external_sites/dosdemos.png",
        allowed_hostnames=["dosdemos.com", "www.dosdemos.com"],
    )
    pattern = "/demo/<int>"


class ZXPressIssue(AbstractBaseUrl):
    site = Site("ZXPress", url="https://zxpress.ru/")
    canonical_format = "https://zxpress.ru/issue.php?id=%s"
    tests = [
        # keep as regex_match to preserve the anchor fragment
        regex_match(r"https?://(?:www\.)?zxpress\.ru/issue\.php\?id=(\d+\#\w+)"),
    ]


class ZxTunesArtist(AbstractBaseUrl):
    site = Site("ZXTunes", url="http://zxtunes.com/")
    canonical_format = "http://zxtunes.com/author.php?id=%s&ln=eng"
    tests = [
        query_path_match("/author.php", "id"),
    ]


gameboy_demospotting = Site(
    "Gameboy Demospotting",
    classname="gameboydemospotting",
    url="http://gameboy.modermodemet.se/",
    allowed_hostnames=["gameboy.modermodemet.se"],
)


class GameboyDemospottingAuthor(AbstractBaseUrl):
    site = gameboy_demospotting
    canonical_format = "http://gameboy.modermodemet.se/en/author/%s"
    tests = [
        path_regex_match(r"/\w+/author/(\d+)"),
    ]


class GameboyDemospottingDemo(AbstractBaseUrl):
    site = gameboy_demospotting
    canonical_format = "http://gameboy.modermodemet.se/en/demo/%s"
    tests = [
        path_regex_match(r"/\w+/demo/(\d+)"),
    ]


pixeljoint = Site("Pixeljoint", url="http://pixeljoint.com/")


class PixeljointArtist(UrlPattern):
    site = pixeljoint
    pattern = "/p/<int>.htm"


class PixeljointImage(UrlPattern):
    site = pixeljoint
    pattern = "/pixelart/<int>.htm"


plus4world = Site(
    "Plus/4 World",
    classname="plus4world",
    url="http://plus4world.powweb.com/",
    allowed_hostnames=["plus4world.powweb.com"],
)


class Plus4WorldProduction(UrlPattern):
    site = plus4world
    pattern = "/software/<slug>"


class Plus4WorldGroup(UrlPattern):
    site = plus4world
    pattern = "/groups/<slug>"


class Plus4WorldMember(UrlPattern):
    site = plus4world
    pattern = "/members/<slug>"


class Plus4WorldProfile(UrlPattern):
    site = plus4world
    pattern = "/profile/<slug>"


class Plus4WorldCompo(UrlPattern):
    site = plus4world
    pattern = "/compos/<int>"


bandcamp = Site("Bandcamp")


class BandcampArtist(AbstractBaseUrl):
    site = bandcamp
    canonical_format = "https://%s.bandcamp.com/"
    tests = [
        regex_match(r"https?://([\w-]+)\.bandcamp\.com/?$"),
    ]


class BandcampTrack(AbstractBaseUrl):
    site = bandcamp

    def match_bandcamp_release(urlstring, url):
        regex = re.compile(r"https?://([\w-]+)\.bandcamp\.com/track/([\w-]+)", re.I)
        match = regex.match(urlstring)
        if match:
            domain, name = match.groups()
            return "%s/%s" % (domain, name)

    tests = [match_bandcamp_release]

    def __str__(self):
        (domain, name) = self.param.split("/")
        return "https://%s.bandcamp.com/track/%s" % (domain, name)


class TwitchChannel(UrlPattern):
    site = Site("Twitch", url="https://twitch.tv/", allowed_hostnames=["m.twitch.tv", "twitch.tv", "www.twitch.tv"])
    pattern = "/<slug>"


speccypl = Site("speccy.pl", classname="speccypl", url="http://speccy.pl/")


class SpeccyPlProduction(UrlPattern):
    site = speccypl
    pattern = "/archive/prod.php?id=<int>"


class SpeccyPlAuthor(UrlPattern):
    site = speccypl
    pattern = "/archive/author.php?id=<int>"


class AtarikiEntry(UrlPattern):
    site = Site("Atariki", url="http://atariki.krap.pl/")
    pattern = "/index.php/<str>"


defacto2 = Site("Defacto2", url="https://defacto2.net/")


class Defacto2File(UrlPattern):
    site = defacto2
    pattern = "/f/<slug>"


class Defacto2Group(UrlPattern):
    site = defacto2
    pattern = "/g/<slug>"


class Defacto2Person(UrlPattern):
    site = defacto2
    pattern = "/p/<slug>"


sixteencolors = Site(
    "16colors",
    url="https://16colo.rs/",
    classname="sixteencolors",
    icon_path="images/icons/external_sites/16colors.png",
)


class SixteenColorsPack(UrlPattern):
    site = sixteencolors
    pattern = "/pack/<slug>/"


class SixteenColorsArtist(UrlPattern):
    site = sixteencolors
    pattern = "/artist/<slug>"


class SixteenColorsGroup(UrlPattern):
    site = sixteencolors
    pattern = "/group/<slug>"


shadertoy = Site("Shadertoy", url="https://www.shadertoy.com/")


class ShadertoyUser(UrlPattern):
    site = shadertoy
    pattern = "/user/<slug>"


class ShadertoyShader(UrlPattern):
    site = shadertoy
    pattern = "/view/<slug>"


tic80 = Site(
    "TIC-80",
    url="https://tic80.com/",
    classname="tic80",
    allowed_hostnames=["tic80.com", "tic.computer", "www.tic80.com", "www.tic.computer"],
)


class Tic80Dev(UrlPattern):
    site = tic80
    pattern = "/dev?id=<int>"


class Tic80Cart(UrlPattern):
    site = tic80
    pattern = "/play?cart=<int>"


lexaloffle = Site("Pico-8", url="https://www.lexaloffle.com/", long_name="Lexaloffle", classname="pico8")


class Pico8User(UrlPattern):
    site = lexaloffle
    pattern = "/bbs/?uid=<int>"


class Pico8Cart(UrlPattern):
    site = lexaloffle
    pattern = "/bbs/?tid=<int>"


bbsmates = Site("BBSmates", url="http://www.bbsmates.com/")


class BBSmatesBBS(UrlPattern):
    site = bbsmates
    pattern = "/viewbbs.aspx?id=<int>"


telnetbbsguide = Site("Telnet BBS Guide", url="https://www.telnetbbsguide.com/", classname="telnetbbsguide")


class TelnetBBSGuideBBS(UrlPattern):
    site = telnetbbsguide
    pattern = "/bbs/<slug>/"


class LinkedInUser(UrlPattern):
    site = Site("LinkedIn", url="https://www.linkedin.com/", classname="linkedin")
    pattern = "/in/<slug>"


class InstagramAccount(UrlPattern):
    site = Site("Instagram", url="https://www.instagram.com/", classname="instagram")
    pattern = "/<slug>"


class PolyworkUser(UrlPattern):
    site = Site(
        "Polywork",
        url="https://www.polywork.com/",
        classname="polywork",
        allowed_hostnames=["www.polywork.com", "poly.work"],
    )
    pattern = "/<slug>"


class TikTokUser(UrlPattern):
    site = Site("TikTok", url="https://www.tiktok.com/", classname="tiktok")
    pattern = "/@<slug>"


class DOPEdition(AbstractBaseUrl):
    site = Site(
        "DOP",
        long_name="The Diskmag Onlinification Project",
        url="https://diskmag.conspiracy.hu/",
        allowed_hostnames=["diskmag.conspiracy.hu", "www.diskmag.net", "diskmag.net"],
        classname="dop",
    )

    def match_dop_edition(urlstring, url):
        regex = re.compile(r"\/magazine\/([^\/]+)\/\#\/edition\=(\w+)", re.I)
        match = regex.search(urlstring)
        if match:
            magazine, edition = match.groups()
            return "%s/%s" % (magazine, edition)

    tests = [match_dop_edition]

    def __str__(self):
        (magazine, edition) = self.param.split("/")
        return "https://diskmag.conspiracy.hu/magazine/%s/#/edition=%s" % (magazine, edition)


class EventsRetrosceneRelease(AbstractBaseUrl):
    site = Site(
        "Retroscene events",
        url="https://events.retroscene.org/",
        icon_path="images/icons/external_sites/events_retroscene.png",
    )
    canonical_format = "https://events.retroscene.org/%s"
    tests = [
        path_regex_match(r"/((?!files)[\w-]+/[\w-]+/\d+)"),
    ]


class MastodonAccount(AbstractBaseUrl):
    site = Site(
        "Mastodon",
        classname="mastodon",
        allowed_hostnames=[
            "icosahedron.website",
            "troet.cafe",
            "mastodon.gamedev.place",
            "chaos.social",
            "mastodon.social",
            "techhub.social",
            "graphics.social",
            "mastodon.world",
            "mastodon.online",
            "sueden.social",
            "social.tchncs.de",
            "tech.lgbt",
            "bitbang.social",
            "genart.social",
            "woof.tech",
            "abraum.social",
            "oldbytes.space",
            "mstdn.social",
            "mastodonapp.uk",
            "vis.social",
            "6t.vc",
            "mas.to",
            "toot.aquilenet.fr",
            "wetdry.world",
            "tooting.ch",
            "kolektiva.social",
            "social.nano.lgbt",
            "fosstodon.org",
            "nepeta.moe",
            "s.basspistol.org",
            "deadinsi.de",
            "digipres.club",
            "livellosegreto.it",
            "mastodon.coffee",
            "chitter.xyz",
            "haunted.computer",
            "topspicy.social",
            "floss.social",
            "loud.computer",
            "mathstodon.xyz",
            "infosec.exchange",
            "mastodon.top",
            "ravenation.club",
            "toot.cat",
            "nrw.social",
        ],
    )

    tests = [
        lambda urlstring, url: urlstring  # return full url
    ]
    canonical_format = "%s"


class SpectrumComputingRelease(AbstractBaseUrl):
    site = Site(
        "Spectrum Computing",
        url="https://spectrumcomputing.co.uk/",
        allowed_hostnames=["spectrumcomputing.co.uk", "www.spectrumcomputing.co.uk"],
    )
    canonical_format = "https://spectrumcomputing.co.uk/entry/%s"
    tests = [
        path_regex_match(r"/entry/(\d+)"),
        querystring_match(r"https?://(?:www\.)?spectrumcomputing\.co\.uk/index\.php", "id", othervars={"cat": "96"}),
    ]


livecode = Site("Livecode", url="https://livecode.demozoo.org/")


class LivecodeDemozooEvent(UrlPattern):
    site = livecode
    pattern = "/serie/<str>.html"


class AtariLegendMenuset(UrlPattern):
    site = Site("Atari Legend", url="https://www.atarilegend.com/")
    pattern = "/menusets/<int>"


scenegraphics = Site(
    "scene.graphics",
    classname="scenegraphics",
    url="https://scene.graphics/",
    icon_path="images/icons/external_sites/scenegraphics.png",
)


class ScenegraphicsProduction(UrlPattern):
    site = scenegraphics
    canonical_format = "https://scene.graphics/%s"
    tests = [
        path_regex_match(r"/((?:amiga|c64|music)/[\w-]+)"),
    ]
    supports_embed_data = True

    def get_embed_data(self):
        platform, slug = self.param.split("/")
        if platform != "c64":
            return None

        response = requests.get(f"https://scene.graphics/catalogue-data/p/{slug}.json").json()
        id = response["id"]
        return {
            "video_width": 768,
            "video_height": 544,
            "thumbnail_url": f"https://scene.graphics/img/{id}/cover.png",
            "thumbnail_width": 392,
            "thumbnail_height": 272,
        }

    def get_embed_html(self, width, height, autoplay=True):
        embed_url = f"https://embed.scene.graphics/{self.param}"

        return format_html(
            """<iframe width="{}" height="{}" src="{}" frameborder="0" allowfullscreen></iframe>""",
            width,
            height,
            embed_url,
        )


class ScenegraphicsGroup(UrlPattern):
    site = scenegraphics
    pattern = "/group/<slug>"


class ScenegraphicsScener(UrlPattern):
    site = scenegraphics
    pattern = "/scener/<slug>"


class ScenegraphicsParty(UrlPattern):
    site = scenegraphics
    pattern = "/party/<slug>"


RELEASER_LINK_TYPES = [
    TwitterAccount,
    BlueskyAccount,
    SceneidAccount,
    SlengpungUser,
    AmpAuthor,
    AmpGroup,
    CsdbScener,
    CsdbGroup,
    NectarineArtist,
    NectarineGroup,
    BitjamAuthor,
    ArtcityArtist,
    MobygamesDeveloper,
    AsciiarenaArtist,
    AsciiarenaCrew,
    PouetGroup,
    ScenesatAct,
    ZxdemoAuthor,
    FacebookPage,
    Defacto2Group,
    Defacto2Person,
    PushnpopGroup,
    PushnpopProfile,
    SceneOrgFolder,
    FujiologyFolder,
    GooglePlusPage,
    SoundcloudUser,
    HearthisUser,
    YoutubeUser,
    YoutubeChannel,
    TwitchChannel,
    DeviantartUser,
    ModarchiveMember,
    WikipediaPage,
    SpeccyWikiPage,
    DiscogsArtist,
    DiscogsLabel,
    C64chScener,
    C64chGroup,
    HallOfLightArtist,
    SpotifyArtist,
    KestraBitworldAuthor,
    GithubAccount,
    GithubRepo,
    AtarimaniaPage,
    GameboyDemospottingAuthor,
    PixeljointArtist,
    ZxArtAuthor,
    ZxArtGroup,
    ZxTunesArtist,
    InternetArchivePage,
    Plus4WorldGroup,
    Plus4WorldMember,
    Plus4WorldProfile,
    BandcampArtist,
    VimeoUser,
    SpeccyPlAuthor,
    AtarikiEntry,
    SixteenColorsArtist,
    SixteenColorsGroup,
    ShadertoyUser,
    Tic80Dev,
    Pico8User,
    LinkedInUser,
    InstagramAccount,
    PolyworkUser,
    TikTokUser,
    AtariLegendMenuset,
    MastodonAccount,
    DemopartyNetUser,
    WaybackMachinePage,
    TelnetLink,
    SSHLink,
    CablesUser,
    DeepSIDProfile,
    ScenegraphicsGroup,
    ScenegraphicsScener,
    EmailLink,
    BaseUrl,
]

PRODUCTION_LINK_TYPES = [
    PouetProduction,
    AmpModule,
    CsdbRelease,
    ZxdemoItem,
    Defacto2File,
    YoutubeVideo,
    VimeoVideo,
    DemosceneTvVideo,
    CappedVideo,
    DhsVideoDbVideo,
    DosDemosVideo,
    AsciiarenaRelease,
    KestraBitworldRelease,
    StonishDisk,
    ArtcityImage,
    ScenesatTrack,
    ModlandFile,
    SoundcloudTrack,
    HearthisTrack,
    BandcampTrack,
    CsdbMusic,
    NectarineSong,
    ModarchiveModule,
    BitjamSong,
    PushnpopProduction,
    SpotifyTrack,
    Plus4WorldProduction,
    SpeccyPlProduction,
    AtarikiEntry,
    SixteenColorsPack,
    ShadertoyShader,
    AmigascneFile,
    PaduaOrgFile,  # sites mirrored by scene.org - must come before SceneOrgFile
    SceneOrgFile,
    FujiologyFile,
    UntergrundFile,
    GithubAccount,
    GithubRepo,
    GithubDirectory,
    WikipediaPage,
    SpeccyWikiPage,
    AtarimaniaPage,
    HallOfLightGame,
    PixeljointImage,
    DiscogsRelease,
    C64chProduction,
    ZxArtProduction,
    ZxArtPicture,
    ZxArtMusic,
    ZXPressIssue,
    InternetArchivePage,
    GameboyDemospottingDemo,
    Tic80Cart,
    Pico8Cart,
    DOPEdition,
    EventsRetrosceneRelease,
    SpectrumComputingRelease,
    WaybackMachinePage,
    CablesProd,
    DeepSIDTrack,
    ScenegraphicsProduction,
    BaseUrl,
]

EMBEDDABLE_PRODUCTION_LINK_TYPES = [pl for pl in PRODUCTION_LINK_TYPES if pl.supports_embed_data]

PRODUCTION_DOWNLOAD_LINK_TYPES = [
    "AmpModule",
    "AmigascneFile",
    "SceneOrgFile",
    "FujiologyFile",
    "UntergrundFile",
    "PaduaOrgFile",
    "ModlandFile",
]

PRODUCTION_EXTERNAL_LINK_TYPES = [
    "PouetProduction",
    "CsdbRelease",
    "CsdbMusic",
    "ZxdemoItem",
    "YoutubeVideo",
    "VimeoVideo",
    "DemosceneTvVideo",
    "CappedVideo",
    "DhsVideoDbVideo",
    "DosDemosVideo",
    "AsciiarenaRelease",
    "ScenesatTrack",
    "ModarchiveModule",
    "BitjamSong",
    "SoundcloudTrack",
    "HearthisTrack",
    "NectarineSong",
    "KestraBitworldRelease",
    "PushnpopProduction",
    "WikipediaPage",
    "SpeccyWikiPage",
    "SpotifyTrack",
    "BandcampTrack",
    "StonishDisk",
    "GithubAccount",
    "GithubRepo",
    "GithubDirectory",
    "AtarimaniaPage",
    "HallOfLightGame",
    "DiscogsRelease",
    "ZxArtProduction",
    "ZxArtPicture",
    "ZxArtMusic",
    "ZXPressIssue",
    "C64chProduction",
    "InternetArchivePage",
    "GameboyDemospottingDemo",
    "Defacto2File",
    "PixeljointImage",
    "ArtcityImage",
    "Plus4WorldProduction",
    "SpeccyPlProduction",
    "AtarikiEntry",
    "SixteenColorsPack",
    "ShadertoyShader",
    "Tic80Cart",
    "Pico8Cart",
    "DOPEdition",
    "EventsRetrosceneRelease",
    "SpectrumComputingRelease",
    "CablesProd",
    "DeepSIDTrack",
    "ScenegraphicsProduction",
]

PARTY_LINK_TYPES = [
    DemopartyNetParty,
    PartyWikiParty,
    SlengpungParty,
    PouetParty,
    CsdbEvent,
    BreaksAmigaParty,
    SceneOrgFolder,
    FujiologyFolder,
    TwitterAccount,
    BlueskyAccount,
    ZxdemoParty,
    PushnpopParty,
    KestraBitworldParty,
    YoutubeUser,
    YoutubeChannel,
    TwitchChannel,
    MastodonAccount,
    FacebookPage,
    GooglePlusPage,
    GooglePlusEvent,
    LanyrdEvent,
    WikipediaPage,
    Plus4WorldCompo,
    SpeccyWikiPage,
    ZxArtParty,
    AtarikiEntry,
    InstagramAccount,
    C64chParty,
    TikTokUser,
    ScenegraphicsParty,
    WaybackMachinePage,
    BaseUrl,
]

PARTY_SERIES_LINK_TYPES = [
    PouetPartySeries,
    KestraBitworldPartySeries,
    TwitterAccount,
    BlueskyAccount,
    YoutubeUser,
    YoutubeChannel,
    TwitchChannel,
    MastodonAccount,
    FacebookPage,
    WikipediaPage,
    SpeccyWikiPage,
    AtarikiEntry,
    InstagramAccount,
    LivecodeDemozooEvent,
    TikTokUser,
    WaybackMachinePage,
    DemopartyNetPartySeries,
    BaseUrl,
]

BBS_LINK_TYPES = [
    PouetBBS,
    CsdbBBS,
    TelnetLink,
    SSHLink,
    KestraBitworldAuthor,
    BBSmatesBBS,
    Defacto2Group,
    TelnetBBSGuideBBS,
    TwitterAccount,
    BlueskyAccount,
    YoutubeUser,
    YoutubeChannel,
    TwitchChannel,
    FacebookPage,
    WikipediaPage,
    SpeccyWikiPage,
    AtarikiEntry,
    InstagramAccount,
    WaybackMachinePage,
    BaseUrl,
]

TOURNAMENT_LINK_TYPES = [YoutubeVideo, VimeoVideo, ShadertoyShader, Tic80Cart, BaseUrl]

# Links that should be kept for archiving purposes, but not shown or available for editing
ARCHIVED_LINK_TYPES = [
    "ZxdemoAuthor",
    "ZxdemoItem",
    "ZxdemoParty",
    "PushnpopProduction",
    "PushnpopParty",
    "PushnpopGroup",
    "PushnpopProfile",
    "DemosceneTvVideo",
    "StonishDisk",
    "LanyrdEvent",
    "GooglePlusPage",
    "GooglePlusEvent",
    "CappedVideo",
]


def grok_link_by_types(urlstring, link_types):
    """
    Try to turn urlstring into a link object by matching it against each of the link types in
    the link_type list. If none of them match, return None.
    """
    try:
        url = urllib.parse.urlparse(urlstring)
    except ValueError:
        return None
    for link_type in link_types:
        link = link_type.match(urlstring, url)
        if link:
            return link
