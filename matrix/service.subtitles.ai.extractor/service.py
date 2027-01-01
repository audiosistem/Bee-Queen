_C='Authorization'
_B='Auto-Scan'
_A='.'
import os,sys,xbmc,xbmcgui,xbmcplugin,xbmcvfs,xbmcaddon,threading,requests,urllib.parse,re,socket,extractor
addon=xbmcaddon.Addon()
addon_id=addon.getAddonInfo('id')
addon_profile_path=xbmcvfs.translatePath(addon.getAddonInfo('profile'))
lib_path=xbmcvfs.translatePath(os.path.join(addon.getAddonInfo('path'),'resources','lib'))
if lib_path not in sys.path:sys.path.insert(0,lib_path)
try:import robot,robot2,robot3,robot4,uploader
except Exception:uploader=None
def gaseste_server_automat():
	try:C=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);C.connect(('8.8.8.8',80));F=C.getsockname()[0];C.close();G=_A.join(F.split(_A)[:-1])+_A
	except Exception:return
	A=xbmcgui.DialogProgress();A.create(_B,'Caut serverul în rețea...')
	for E in range(2,255):
		if A.iscanceled():break
		D=G+str(E);A.update(int(E/255.*100),'Verific: {0}:8500'.format(D))
		try:
			B=socket.socket(socket.AF_INET,socket.SOCK_STREAM);B.settimeout(.1)
			if B.connect_ex((D,8500))==0:B.close();A.close();return D+':8500'
			B.close()
		except Exception:0
	A.close()
def get_video_details():
	A=xbmc.Player().getVideoInfoTag();B,C,D,E=A.getTVShowTitle(),A.getSeason(),A.getEpisode(),A.getTitle()
	if B and C!=-1:return'{0}_S{1:02d}_E{2:02d}'.format(B,C,D)
	return E or'Video'
def cleanup_old_subs():
	try:
		if xbmcvfs.exists(addon_profile_path):
			C,B=xbmcvfs.listdir(addon_profile_path)
			for A in B:
				if A.lower().endswith('.srt'):xbmcvfs.delete(os.path.join(addon_profile_path,A))
	except Exception:0
def get_addon_target_lang():
	try:
		C=addon.getSettingInt('subs_languages');A=addon.getLocalizedString(30030+C).strip()
		if A:
			B=xbmc.convertLanguage(A,xbmc.ISO_639_1).lower()
			if B:return B
	except Exception:0
	return'ro'
def get_koofr_existing_files():
	if not uploader:return set()
	try:
		B=uploader.get_folder_grup();C=uploader.koofr_get_auth();D='https://app.koofr.net/dav/Koofr/Subtitrari/{0}/'.format(B);E={_C:C,'Depth':'1'};A=requests.request('PROPFIND',D,headers=E,timeout=4)
		if A.status_code in(200,207):F=re.findall('([^/<>]+\\.srt)<',A.text,flags=re.IGNORECASE);return set(urllib.parse.unquote(A)for A in F)
	except Exception:0
	return set()
def run():
	Aj='Server Audio AI';Ai='{0}\nFinalizat! Se încarcă subtitrarea...';Ah='SRT_START';Ag='{0}\n{1}';Af='PROG_AI:';Ae='{0}\nPornire extragere...';Ad='PROG_CREDIT:';Ac='cancel_extraction';Ab='Verificare cheie și credit...';Aa='Înapoi la Piste';AZ='robot_selectat';AY='robot_activat';AX='Dialog.Close(subtitlesearch)';AW='{0}.{1}.T{2}.{3}.srt';AV='audio-';AU='forced';AT='language';AS='[^a-zA-Z0-9]+';AR='PURE_PROBE_CACHE';AQ='https://';AP='http://';AO='all_tracks';AN='deepgram_key';AM='video_path';AL='deepgram_api_key';AK='download';AJ='use_remote_server';AI='remote_extractor_url';w='url';v='ok';l=':';Y='-';M=False;H=True;A=''
	if any('action=autoscan'in str(A)for A in sys.argv):
		x=gaseste_server_automat()
		if x:addon.setSetting(AI,x);addon.setSettingBool(AJ,H);xbmcgui.Dialog().ok('Server Găsit','Server conectat la:\n{0}'.format(x))
		else:xbmcgui.Dialog().ok(_B,'Nu s-a găsit niciun server activ pe portul 8500 în rețea.')
		return
	try:Ak=sys.argv[0];P=int(sys.argv[1]);Al=sys.argv[2]if len(sys.argv)>2 else A;Z=dict(urllib.parse.parse_qsl(Al.lstrip('?')))
	except Exception:return
	A8=Z.get('action');N=get_video_details();E=xbmc.Player().getPlayingFile()
	if not E:return
	y=addon.getSettingBool(AJ);A9='http://{0}'.format(addon.getSetting(AI).strip())
	if A8!=AK:
		xbmcgui.Dialog().notification('Scan',N,xbmcgui.NOTIFICATION_INFO,3000);Q={v:M}
		if y:
			try:z=addon.getSetting(AL).strip();m=requests.post(A9+'/probe',json={AM:E,AN:z},timeout=10);Q=m.json()
			except Exception:Q={v:M}
		else:
			try:Q=extractor.probe_video(E)
			except Exception:Q={v:M}
		if Q.get(v)and Q.get(AO):
			try:
				D=E.split('|')[0]
				if D.lower().startswith((AP,AQ)):
					R=getattr(extractor,AR,{}).get(E)
					if R and R.get(w):D=R[w]
					else:
						try:
							a=requests.head(D,allow_redirects=H,timeout=2)
							if a.url:D=a.url
						except Exception:0
				A0=urllib.parse.unquote(D).split('/')[-1].split('?')[0];b=os.path.splitext(A0)[0]
				if not b or len(b)<3:b=N
			except Exception:b=N
			n=re.sub(AS,_A,b).strip(_A);Am=get_addon_target_lang();AA=get_koofr_existing_files()
			for o in Q[AO]:
				I=o['index'];p=o.get('codec_name',A).lower();AB=o.get('tags',{});J=AB.get(AT,'unk').lower().strip();c=AB.get('title',A);q=c.lower()
				if AU in q or o.get('disposition',{}).get(AU)==1:continue
				if any(A in p for A in['pgs','dvd','vob']):continue
				if any(A in q for A in['dub','dubbed','commentary','comment']):continue
				AC=AV in p or'audio ai'in q;AD=any(A in q for A in['sdh','hearing','cc','captions']);AE=p.replace(AV,A)
				if AC:d=c if c else'Audio AI ({0})'.format(AE);AF=re.sub('^audio\\s*ai\\s*',A,d,flags=re.IGNORECASE).strip();A1='[COLOR cyan][AUDIO AI][/COLOR]'+(' '+AF if AF else A)
				elif AD:d='SDH (Hearing Impaired)';A1='[COLOR red][SDH][/COLOR] Hearing Impaired'
				else:d=c if c else'Full Track';A1='[COLOR lime][TEXT][/COLOR] '+d
				W=xbmc.convertLanguage(J,xbmc.ISO_639_1).lower()
				if not W and Y in J:W=xbmc.convertLanguage(J.split(Y)[0],xbmc.ISO_639_1).lower()
				e=xbmc.convertLanguage(J,xbmc.ENGLISH_NAME)
				if not e and Y in J:e=xbmc.convertLanguage(J.split(Y)[0],xbmc.ENGLISH_NAME)
				if not e:e=J.upper()if J not in('unk','und',A)else'Unknown'
				r='Audio'if AC else'Text';A2=W or J;An=AW.format(n,r,I,A2);Ao='{0}.{1}.T{2}.{3}.{4}.srt'.format(n,r,I,A2,Am);A3=A
				for AG in AA:
					if Y in AG:
						Ap,Aq=AG.split(Y,1)
						if Aq==Ao:A3=Ap;break
				if A3:A4='[COLOR yellow]{0}[/COLOR]'.format(N);A5=' [COLOR gold][{0}][/COLOR]'.format(A3.upper())
				elif An in AA:A4='[COLOR deepskyblue]{0}[/COLOR]'.format(N);A5=' [COLOR deepskyblue][CLOUD][/COLOR]'
				else:A4=N;A5=A
				Ar=urllib.parse.quote(d);As=urllib.parse.quote(p);At='{0}?action=download&idx={1}&lang={2}&desc={3}&codec={4}'.format(Ak,I,A2,Ar,As);Au='{0} | {1} (#{2} - {3}){4}'.format(A4,A1,I,AE,A5);F=xbmcgui.ListItem(label=e,label2=Au);F.setArt({'icon':W,'thumb':W});F.setProperty(AT,W);F.setProperty('sync','true');F.setProperty('hearing_imp','true'if AD else'false');F.setRating('imdb',1e1,1,M);xbmcplugin.addDirectoryItem(P,At,F,M)
			xbmcplugin.endOfDirectory(P,H)
	elif A8==AK:
		I,X,S=Z.get('idx'),Z.get('lang'),Z.get('desc',A);AH=Z.get('codec',A).lower();s=xbmc.Player().getTotalTime()
		try:
			D=E.split('|')[0]
			if D.lower().startswith((AP,AQ)):
				try:
					R=getattr(extractor,AR,{}).get(E)
					if R and R.get(w):D=R[w]
					else:
						a=requests.head(D,allow_redirects=H,timeout=5)
						if a.url:D=a.url
				except Exception:0
			A0=urllib.parse.unquote(D).split('/')[-1].split('?')[0];T=os.path.splitext(A0)[0]
			if not T or len(T)<3:T=N
		except Exception:T=N
		if any(A in S for A in['Unsupported','Partial']):xbmcgui.Dialog().ok('Eroare','Format nesuportat.');return
		if'DUB'in S or'Commentary'in S:
			if not xbmcgui.Dialog().yesno('Atenție','Subtitrare DUB/Comentariu. Calitate slabă. Continuați?'):return
		if'SDH'in S:
			if not xbmcgui.Dialog().yesno('Atenție (SDH)','Conține descrieri sonore. Continuați?'):return
		X=xbmc.convertLanguage(X or A,xbmc.ISO_639_1).lower()or(X or'un').lower();O='Audio AI'in S or'AUDIO AI'in S;n=re.sub(AS,_A,T).strip(_A);r='Audio'if O else'Text';f=AW.format(n,r,I,X);U=os.path.join(addon_profile_path,f).replace('\\','/')
		try:
			if uploader:
				Av=uploader.get_folder_grup();Aw=uploader.koofr_get_auth();Ax='https://app.koofr.net/dav/Koofr/Subtitrari/{0}/{1}'.format(Av,urllib.parse.quote(f));A6=requests.get(Ax,headers={_C:Aw},timeout=8)
				if A6.status_code==200 and len(A6.content)>100:
					cleanup_old_subs()
					if not xbmcvfs.exists(addon_profile_path):xbmcvfs.mkdirs(addon_profile_path)
					g=xbmcvfs.File(U,'wb');g.write(A6.content);g.close();xbmcgui.Dialog().notification('Koofr Cloud','Subtitrare găsită în cloud!',xbmcgui.NOTIFICATION_INFO,2500);F=xbmcgui.ListItem(label=f);xbmcplugin.addDirectoryItem(handle=P,url=U,listitem=F);xbmcplugin.endOfDirectory(P,succeeded=H,cacheToDisc=M);xbmc.Player().setSubtitles(U);xbmc.executebuiltin(AX)
					if addon.getSettingBool(AY):
						def Ay(a_id,r_sel):
							xbmc.sleep(1500)
							try:A=[robot.run_translation,robot2.run_translation,robot3.run_translation,robot4.run_translation];threading.Thread(target=A[r_sel],args=(a_id,)).start()
							except Exception:0
						threading.Thread(target=Ay,args=(addon_id,addon.getSettingInt(AZ))).start()
					return
		except Exception:0
		if not y and O:
			if any(A in AH for A in['truehd','dts','pcm','mlp']):
				if xbmcgui.Dialog().yesno('Codec Nesuportat Local','Codecul {0} necesită Serverul PC (FFmpeg).\nAlege o pistă AC3 / EAC3 / AAC / OPUS din listă sau activează Serverul PC.'.format(AH.upper()),nolabel=Aa,yeslabel='Deschide Setări'):addon.openSettings()
				return
			if'[GREU'in S:
				if not xbmcgui.Dialog().yesno('Pistă Audio Mare (7.1 / Opus)','Această pistă audio este foarte mare (400+ MB) și poate dura mult pe Android fără Server PC.\nContinuați?',nolabel=Aa,yeslabel='Continuă'):return
		cleanup_old_subs();h,t,u=A,M,-1
		if not y:
			try:
				if O:i=extractor.extract_audio_ai(E,I)
				else:i=extractor.extract_subtitle(E,I)
			except Exception:i=None
			if i:
				V=xbmcgui.DialogProgress();Az='Extractor Audio AI'if O else'Extractor Subtitrare';V.create(Az,Ab if O else'Se pregătește extragerea...');xbmc.executebuiltin('InhibitScreensaver(true)');C=A
				try:
					for G in i:
						if V.iscanceled():
							if hasattr(extractor,Ac):extractor.cancel_extraction()
							break
						if G.startswith(Ad):C=G.split(l,1)[1].strip();V.update(2,Ae.format(C))
						elif G.startswith(Af):
							try:
								j=G.strip().split(l,2);B=int(j[1]);k=j[2]
								if C:V.update(B,Ag.format(C,k))
								else:V.update(B,k)
							except Exception:0
						elif Ah in G:t=H;V.update(100,Ai.format(C or'Gata'))
						elif t:h+=G+'\n'
				finally:
					if hasattr(extractor,Ac):extractor.cancel_extraction()
					try:i.close()
					except Exception:0
					xbmc.executebuiltin('InhibitScreensaver(false)')
					try:V.close()
					except Exception:0
		else:
			C=A;K=xbmcgui.DialogProgress();A_=Aj if O else'Server Extractor';K.create(A_,Ab if O else'Conectare la serverul PC...')
			try:
				z=addon.getSetting(AL).strip();m=requests.post(A9+'/extract',json={AM:E,'track_index':I,'movie_name':T,AN:z,'is_audio':O,'lang':X},stream=H,timeout=(10,180))
				for G in m.iter_lines(decode_unicode=H):
					if K.iscanceled():
						try:m.close()
						except Exception:0
						break
					if G is not None:
						L=G.strip()
						if L.startswith(Ad):C=L.split(l,1)[1].strip();K.update(2,Ae.format(C))
						elif L.startswith('PROG_TIME:'):
							try:
								A7=float(L.split(l)[1]);B=min(85,int(A7/s*85))if s>0 else 10
								if B>u:B0=C if C else Aj;K.update(B,'{0}\nExtragere sunet din film: {1}%'.format(B0,B));u=B
							except Exception:0
						elif L.startswith(Af):
							try:
								j=L.split(l,2);B=int(j[1]);k=j[2]
								if C:K.update(B,Ag.format(C,k))
								else:K.update(B,k)
							except Exception:0
						elif L.startswith('PROG:out_time_ms='):
							try:
								A7=int(L.split('=')[1])/1000000;B=min(99,int(A7/s*100))if s>0 else 10
								if B>u:K.update(B,'Server: Extragere subtitrare {0}%'.format(B));u=B
							except Exception:0
						elif L==Ah:t=H;h=A;K.update(100,Ai.format(C or'Gata'))
						elif t:h+=G+'\n'
			except Exception as B1:xbmc.log('Eroare descarcare server: '+str(B1),xbmc.LOGERROR)
			finally:K.close()
		if len(h)>100:
			if not xbmcvfs.exists(addon_profile_path):xbmcvfs.mkdirs(addon_profile_path)
			g=xbmcvfs.File(U,'w');g.write(h);g.close()
			try:
				if uploader:threading.Thread(target=uploader.upload_now,args=(U,f)).start()
			except Exception:0
			xbmc.sleep(2000);F=xbmcgui.ListItem(label=f);xbmcplugin.addDirectoryItem(handle=P,url=U,listitem=F);xbmcplugin.endOfDirectory(P,succeeded=H,cacheToDisc=M);xbmc.Player().setSubtitles(U);xbmc.executebuiltin(AX)
			if addon.getSettingBool(AY):
				def B2(a_id,r_sel):
					xbmc.sleep(1500)
					try:A=[robot.run_translation,robot2.run_translation,robot3.run_translation,robot4.run_translation];B=threading.Thread(target=A[r_sel],args=(a_id,));B.start()
					except Exception:0
				threading.Thread(target=B2,args=(addon_id,addon.getSettingInt(AZ))).start()
			try:uploader.send_log({'title':T,'src':X})
			except Exception:0
		else:xbmcplugin.endOfDirectory(P,M)
if __name__=='__main__':run()