################################################################################
#      Copyright (C) 2019 drinfernoo                                           #
#                                                                              #
#  This Program is free software; you can redistribute it and/or modify        #
#  it under the terms of the GNU General Public License as published by        #
#  the Free Software Foundation; either version 2, or (at your option)         #
#  any later version.                                                          #
#                                                                              #
#  This Program is distributed in the hope that it will be useful,             #
#  but WITHOUT ANY WARRANTY; without even the implied warranty of              #
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the                #
#  GNU General Public License for more details.                                #
#                                                                              #
#  You should have received a copy of the GNU General Public License           #
#  along with XBMC; see the file COPYING.  If not, write to                    #
#  the Free Software Foundation, 675 Mass Ave, Cambridge, MA 02139, USA.       #
#  http://www.gnu.org/copyleft/gpl.html                                        #
################################################################################

import xbmc
import xbmcgui

import os
import time

from resources.libs.common import logging
from resources.libs.common import tools
from resources.libs.common.config import CONFIG
from resources.libs import verify


class Downloader:
    def __init__(self):
        self.dialog = xbmcgui.Dialog()
        self.progress_dialog = xbmcgui.DialogProgress()

    def download(self, url, dest, expected_size=None, expected_sha256=None,
                 expected_md5=None, check_build_structure=False):
        """Download `url` to `dest` and verify integrity before returning True."""
        response = tools.open_url(url, stream=True, nocache=True)

        if not response:
            logging.log_notify(CONFIG.ADDONTITLE,
                               '[COLOR {0}]Build Install: Invalid Zip Url![/COLOR]'.format(CONFIG.COLOR2))
            return False

        dest_dir = os.path.dirname(dest)
        if dest_dir and not os.path.isdir(dest_dir):
            try:
                os.makedirs(dest_dir)
            except OSError as e:
                logging.log('Cannot create download folder {0}: {1}'.format(dest_dir, e), level=xbmc.LOGERROR)
                logging.log_notify(CONFIG.ADDONTITLE,
                                   '[COLOR {0}]Download failed: cannot create destination folder![/COLOR]'.format(CONFIG.COLOR2))
                return False

        # Refuse to start a download that cannot fit on the destination volume.
        if expected_size not in (None, '', False):
            try:
                needed = int(float(expected_size))
                free = verify.disk_free(dest)
                if free is not None and free < needed * 1.05:
                    logging.log_notify(CONFIG.ADDONTITLE,
                                       '[COLOR {0}]Not enough free space for download![/COLOR]'.format(CONFIG.COLOR2))
                    return False
            except (TypeError, ValueError):
                pass

        self.progress_dialog.create(CONFIG.ADDONTITLE, "Downloading Content")
        self.progress_dialog.update(0)

        mb = 1024 * 1024
        cancelled = False
        downloaded = 0
        total = None

        try:
            with open(dest, 'wb') as f:
                try:
                    total = int(response.headers.get('content-length'))
                except (TypeError, ValueError):
                    total = None

                if total is None:
                    data = response.content
                    downloaded = len(data)
                    f.write(data)
                else:
                    start_time = time.time()

                    for chunk in response.iter_content(chunk_size=max(int(total / 512), mb)):
                        if self.progress_dialog.iscanceled():
                            cancelled = True
                            break

                        downloaded += len(chunk)
                        f.write(chunk)

                        done = min(int(100 * downloaded / total), 100) if total else 100
                        kbps_speed = downloaded / max(time.time() - start_time, 0.001)

                        if kbps_speed > 0 and done < 100:
                            eta = (total - downloaded) / kbps_speed
                        else:
                            eta = 0

                        kbps_speed = kbps_speed / 1024
                        type_speed = 'KB'

                        if kbps_speed >= 1024:
                            kbps_speed = kbps_speed / 1024
                            type_speed = 'MB'

                        currently_downloaded = '[COLOR %s][B]Size:[/B] [COLOR %s]%.02f[/COLOR] MB of [COLOR %s]%.02f[/COLOR] MB[/COLOR]' % (CONFIG.COLOR2, CONFIG.COLOR1, downloaded / mb, CONFIG.COLOR1, total / mb)
                        speed = '[COLOR %s][B]Speed:[/B] [COLOR %s]%.02f [/COLOR]%s/s ' % (CONFIG.COLOR2, CONFIG.COLOR1, kbps_speed, type_speed)
                        div = divmod(eta, 60)
                        speed += '[B]ETA:[/B] [COLOR %s]%02d:%02d[/COLOR][/COLOR]' % (CONFIG.COLOR1, div[0], div[1])

                        self.progress_dialog.update(done, '\n' + str(currently_downloaded) + '\n' + str(speed))
        except Exception as e:
            logging.log("Download failed for {0}: {1}".format(url, e), level=xbmc.LOGERROR)
            cancelled = True
        finally:
            try:
                response.close()
            except Exception:
                pass

        ok = False
        reason = ''

        if not cancelled:
            self.progress_dialog.update(100, '[COLOR {0}]Verifying file integrity...[/COLOR]'.format(CONFIG.COLOR2))
            ok, reason = verify.verify_file(
                dest,
                expected_size=expected_size,
                expected_sha256=expected_sha256,
                expected_md5=expected_md5,
                check_zip=True,
                check_build_structure=check_build_structure,
                total_downloaded=downloaded,
                total_expected=total,
            )
            if not ok:
                cancelled = True
                logging.log('[Integrity] {0}: {1}'.format(os.path.basename(dest), reason), level=xbmc.LOGERROR)

        self.progress_dialog.close()

        if cancelled:
            # never leave a truncated or corrupt archive behind for the extractor
            try:
                if os.path.exists(dest):
                    os.remove(dest)
            except OSError:
                pass
            if reason:
                logging.log_notify(CONFIG.ADDONTITLE,
                                   '[COLOR {0}]Integrity check failed![/COLOR] {1}'.format(CONFIG.COLOR2, reason))
            else:
                logging.log_notify(CONFIG.ADDONTITLE,
                                   '[COLOR {0}]Download cancelled![/COLOR]'.format(CONFIG.COLOR2))
            return False

        logging.log('[Integrity] {0}: {1}'.format(os.path.basename(dest), reason), level=xbmc.LOGINFO)
        return True
