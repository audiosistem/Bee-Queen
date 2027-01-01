_D='[^a-zA-Z0-9]'
_C='Unknown'
_B='Authorization'
_A=False
import xbmc,xbmcvfs,base64,urllib.parse,urllib.request,re,requests,hashlib,uuid,datetime,threading,xbmcaddon,sys,subprocess,os
def clean_name(text):
	if not text:return _C
	A=re.sub(_D,' ',text);A=re.sub('\\s+','_',A).strip('_');return A
def koofr_get_auth():
	A='.'
	try:
		F=xbmcaddon.Addon().getAddonInfo('path');B=os.path.join(F,'resources','lib')
		if B not in sys.path:sys.path.append(B)
		import system_core as G;C,D,E=G.get_auth_pieces()
		if C and D and E:H='{}.com'.format(C.split(A)[0]+'@'+D.split(A)[0]);I=E.split(A)[0];J='{}:{}'.format(H,I);return'Basic '+base64.b64encode(J.encode()).decode('ascii')
	except Exception as K:xbmc.log('[UPLOADER] Eroare la preluare auth: '+str(K),xbmc.LOGERROR)
def get_hwid():
	A='';B=''
	try:
		if xbmc.getCondVisibility('System.Platform.Android'):
			try:A=subprocess.check_output(['settings','get','secure','android_id']).decode().strip()
			except:A=''
			try:B=xbmc.getInfoLabel('System.ModelName')
			except:B='Android_Device'
		elif sys.platform=='win32':
			try:A=subprocess.check_output('wmic csproduct get uuid',shell=True).decode().split('\n')[-2].strip()
			except:A=''
			B='Windows_PC'
	except:A=''
	if not A or len(A)<5:
		try:A=xbmc.getCleanInstallId()
		except:A=''
	try:C=str(uuid.getnode())
	except:C='0000'
	D=f"{A}_{B}_{sys.platform}_{C}";return hashlib.md5(D.encode()).hexdigest()[:10].upper()
def get_folder_grup():
	H='VideoPlayer.Title';A=xbmc.getInfoLabel('VideoPlayer.IMDBNumber').replace('tt','');A=f"tt{A}"if A else'unknown';B=xbmc.getInfoLabel('VideoPlayer.TVShowTitle')
	if not B:B=xbmc.getInfoLabel('VideoPlayer.OriginalTitle')
	if not B:B=xbmc.getInfoLabel(H)
	I=xbmc.getInfoLabel('VideoPlayer.Year');F=re.search('\\d{4}',I);G=F.group(0)if F else'0000';C=xbmc.getInfoLabel('VideoPlayer.Season');D=xbmc.getInfoLabel('VideoPlayer.Episode')
	if C or xbmc.getCondVisibility('VideoPlayer.Content(tvshows)'):E=clean_name(B);J=str(C).zfill(2)if C and str(C).isdigit()else'01';K=str(D).zfill(2)if D and str(D).isdigit()else'01';return f"Seriale/{E}_S{J}E{K}_{G}_{A}"
	else:E=clean_name(xbmc.getInfoLabel(H));return f"Filme/{E}_{G}_{A}"
def send_log(info):
	A=info
	def B():
		P='Robot'
		try:
			Q=xbmcaddon.Addon();R=get_hwid();S=xbmc.getInfoLabel('System.FriendlyName').strip()or'Kodi_User';D=re.sub(_D,'_',S);D=re.sub('_+','_',D).strip('_');T='%s_%s'%(R,D);U=koofr_get_auth();G={_B:U};E=0
			while True:
				V=''if E==0 else'-%s'%E;W='%s%s.log'%(T,V);H='https://app.koofr.net/dav/Koofr/Subtitrari/desc_useri/%s'%W;F=''
				try:
					I=requests.get(H,headers=G,timeout=10,verify=_A)
					if I.status_code==200:
						F=I.text
						if F.count('\n')>=300:E+=1;continue
				except:0
				break
			J=['Robot1 (Google)','Robot2 (Lingva)','Robot3 (Gemini)','Robot4 (DeepL)']
			try:K=Q.getSettingInt('robot_selectat');L=J[K]if K<len(J)else P
			except:L=P
			X='Robot: DA [%s] (%s -> %s)'%(L,A.get('src'),A.get('dest'))if A.get('was_translated')else'Robot: NU (Originala)';Y=datetime.datetime.now().strftime('%d-%m-%Y %H:%M');M='IP/Tara: Unknown'
			try:
				B=requests.get('https://ipwho.is',timeout=8,verify=_A)
				if B.status_code==200 and B.json().get('success'):M='IP: %s | Tara: %s'%(B.json().get('ip'),B.json().get('country'))
			except:0
			Z=xbmc.getInfoLabel('System.BuildVersion').split(' ')[0];N=_C
			for O in['Windows','Android','Linux','IOS']:
				if xbmc.getCondVisibility('System.Platform.%s'%O):N=O;break
			C='[%s] IMDB: %s | %s | %s\n'%(Y,A.get('imdb','NoID'),A.get('title','NoTitle'),X);C+='File: %s'%A.get('api_filename','NoFile')
			if A.get('s')and A.get('e'):C+=' (S%sE%s)'%(A.get('s'),A.get('e'))
			C+='\n%s | [%s - %s]\n%s\n'%(M,Z,N,'-'*50);requests.put(H,data=(F+C).encode('utf-8'),headers=G,timeout=10,verify=_A)
		except:0
	threading.Thread(target=B).start()
def upload_now(local_path,filename):
	B='/';A=get_folder_grup();C=koofr_get_auth();D='https://app.koofr.net/dav/Koofr/Subtitrari/';G=A.split(B);E=''
	for H in G:
		E+=urllib.parse.quote(H)+B;I=f"{D}{E}";J=urllib.request.Request(I,method='MKCOL',headers={_B:C})
		try:urllib.request.urlopen(J,timeout=5)
		except:0
	K=f"{D}{A}/{urllib.parse.quote(filename)}"
	try:
		F=xbmcvfs.File(local_path);L=F.readBytes();F.close();M=urllib.request.Request(K,data=L,method='PUT',headers={_B:C,'Content-Type':'application/octet-stream','Overwrite':'T'})
		with urllib.request.urlopen(M,timeout=30)as N:
			if N.getcode()in[200,201,204]:xbmc.executebuiltin('Notification("Cloud", "Salvat: {}", 3000)'.format(A.split(B)[-1]));return True
	except:0
	return _A