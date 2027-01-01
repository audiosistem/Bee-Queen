import xbmc,xbmcgui,xbmcvfs,os,sys
def run_false(sub_addon_id):
	E=sub_addon_id;import xbmcaddon as I;J=I.Addon(E);K=['ro','en','es','fr','de','it','hu','pt','ru','tr','bg','el','pl','cs','nl']
	try:L=J.getSettingInt('subs_languages');B=K[L]
	except:B='ro'
	C=xbmcvfs.translatePath('special://profile/addon_data/%s/'%E);D=xbmcvfs.listdir(C);M=D[1]if isinstance(D,tuple)else D;F=[A for A in M if A.lower().endswith('.srt')and'.tradus.'not in A.lower()]
	if not F:return
	G=F[0];N=os.path.join(C,G);O=os.path.splitext(G)[0];P='%s.%s.srt'%(O,B);H=os.path.join(C,P)
	try:A=xbmcvfs.File(N);Q=A.read();A.close();A=xbmcvfs.File(H,'w');A.write(Q);A.close();xbmc.Player().setSubtitles(H);xbmcgui.Dialog().notification('Robot','Subtitrare %s activată!'%B.upper(),3000)
	except Exception as R:xbmc.log('ROBOT FATAL ERROR: '+str(R),xbmc.LOGERROR)