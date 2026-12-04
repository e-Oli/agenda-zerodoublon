# Maintainer: e-Oli <https://github.com>
# Co-author: Gemini (Google)
pkgname=agenda-zerodoublon
pkgver=5.0
pkgrel=1
pkgdesc="Recherche instantanée et détection de doublons multi-agendas (.ics) — Co-créé par e-Oli & Gemini"
arch=('any')
url="https://github.com/radar-agenda"
license=('MIT')
depends=('python' 'python-flask' 'python-icalendar' 'chromium')
source=("git+$url.git")
sha256sums=('SKIP')

package() {
  cd "$srcdir/agenda-zerodoublon"
  install -Dm755 radar-agenda-server.py "$pkgdir/usr/bin/agenda-zerodoublon-server"
  install -Dm644 index.html "$pkgdir/usr/share/agenda-zerodoublon/index.html"
  install -Dm644 agenda-zerodoublon.png "$pkgdir/usr/share/icons/hicolor/256x256/apps/agenda-zerodoublon.png"
  install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
}
