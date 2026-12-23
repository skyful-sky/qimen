import pytest
from qimen_lab.organizer import approved, sanitize, body, attachments


def test_only_organizer_media_and_no_script_or_footer():
    raw = b"""<main><div class="entry-content"><p>17</p><script>ignored</script>
    <img src="/wp-content/uploads/2026/08/photo.jpg"><nav>ignored</nav>
    <footer>ignored</footer><a href="https://example.org/a.pdf"></a></div></main>"""
    assert sanitize(raw).get_text(strip=True) == "17"
    assert attachments(body(raw)) == ["https://hkjfma.org/wp-content/uploads/2026/08/photo.jpg"]
    with pytest.raises(ValueError):
        body(b"<html><script></script></html>")


@pytest.mark.parametrize('url', ['//hkjfma.org.evil/', '//hkjfma.org@evil.org/', '/wp-admin/',
                                 '/wp-content/uploads/2026/08/%2E%2E/1.jpg', '/img.php/1.jpg',
                                 'javascript:alert(1)', 'http://localhost/', '/p?url=https://example.org'])
def test_invalid_organizer_media(url):
    with pytest.raises(ValueError):
        approved(url, media=True)
