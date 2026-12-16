# -*- coding: utf-8 -*-
# Buy me a coffee (Revolut) - doar codul QR mare, curat, intr-un patrat alb.
# Fara link afisat, fara butoane. Se inchide cu Back.

import hashlib
import os

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

COFFEE_URL = "https://revolut.me/albin09dg?currency=EUR&amount=500"
MEDIA_DIR = os.path.join(xbmcaddon.Addon().getAddonInfo('path'), 'resources', 'media')
LOCAL_QR_IMAGE = os.path.join(MEDIA_DIR, "cod QR.png")


def _get_qr_image(target_url):
    if target_url == COFFEE_URL and os.path.isfile(LOCAL_QR_IMAGE):
        return LOCAL_QR_IMAGE

    qr_path = xbmcvfs.translatePath("special://temp/coffee_qr_{0}.png".format(
        hashlib.md5(target_url.encode()).hexdigest()[:10]))
    if os.path.isfile(qr_path):
        return qr_path
    try:
        import qrcode
        qr = qrcode.QRCode(version=2, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=2)
        qr.add_data(target_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        img.save(qr_path)
        return qr_path if os.path.isfile(qr_path) else None
    except Exception as ex:
        xbmc.log("[Buy me a coffee] Nu am putut genera codul QR: {0}".format(str(ex)), 2)
        return LOCAL_QR_IMAGE if os.path.isfile(LOCAL_QR_IMAGE) else None


class _QRCodeDialog(xbmcgui.WindowDialog):
    def __init__(self, qr_path):
        super(_QRCodeDialog, self).__init__()

        sw = xbmcgui.getScreenWidth() or 1920
        sh = xbmcgui.getScreenHeight() or 1080
        side = min(sw, sh) - 80
        if side < 200:
            side = min(sw, sh)
        x = max(0, (sw - side) // 2)
        y = max(0, (sh - side) // 2)

        self.addControl(xbmcgui.ControlImage(x, y, side, side, qr_path))

    def onAction(self, action):
        if action.getId() in (xbmcgui.ACTION_NAV_BACK, xbmcgui.ACTION_PREVIOUS_MENU):
            self.close()


def _open_url_in_browser(target_url):
    if xbmc.getCondVisibility('system.platform.android'):
        xbmc.executebuiltin('StartAndroidActivity("", "android.intent.action.VIEW", "", "{0}")'.format(target_url))
    else:
        import webbrowser
        webbrowser.open(target_url)


def show_donation():
    # La selectarea rubricii nu se deschide nimic: QR-ul este deja vizibil
    # ca iconita in meniu si mare in panoul din dreapta.
    return
