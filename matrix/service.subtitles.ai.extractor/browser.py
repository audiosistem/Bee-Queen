import xbmc,sys
def open_url():
	E='Minimize';D='System.Platform.Windows';C=' '.join(sys.argv).lower()
	if'gemini'in C:A='https://aistudio.google.com/app/api-keys';B='Copy the Gemini key and return to Kodi at R3'
	elif'deepgram'in C:A='https://console.deepgram.com/login';B='Create/Copy the Deepgram key and paste it in Audio AI'
	else:A='https://www.deepl.com/en/your-account/keys';B='Copy the DeepL key and return to Kodi at R4'
	xbmc.executebuiltin('SendClick(28)');xbmc.sleep(500)
	if xbmc.getCondVisibility('System.Platform.Android'):xbmc.executebuiltin('StartAndroidActivity(,"android.intent.action.VIEW","","{}")'.format(A))
	elif xbmc.getCondVisibility(D):xbmc.executebuiltin('System.Exec("cmd.exe /c start {}")'.format(A));xbmc.executebuiltin(E)
	else:xbmc.executebuiltin('System.Exec("open {}")'.format(A))
	xbmc.sleep(2000);xbmc.executebuiltin('Addon.OpenSettings(service.subtitles.ai.extractor)');xbmc.sleep(800)
	if xbmc.getCondVisibility(D):xbmc.executebuiltin(E)
	xbmc.executebuiltin('Notification("Browser API", "{}", 5000)'.format(B))
if __name__=='__main__':open_url()