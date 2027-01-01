_A='\n'
import xbmc,xbmcgui,xbmcvfs,xbmcaddon,os,re,json,urllib.parse,urllib.request,time,html
from threading import Thread,Lock
try:from.import uploader
except:
	try:import uploader
	except:uploader=None
LINGVA_INSTANCES=['https://lingva.ml','https://translate.plausibility.cloud','https://lingva.lunar.icu','https://translate.projectsegfau.lt','https://translate.dr460nf1r3.org']
def smart_wrap(text,limit=45):
	C=' ';A=text
	try:A=html.unescape(A)
	except:0
	if not A or _A in A or len(A)<=limit:return A
	B=A.split(C);F=len(A)//2;D=0
	for(E,G)in enumerate(B):
		D+=len(G)+1
		if D>=F:return C.join(B[:E+1]).strip()+_A+C.join(B[E+1:]).strip()
	return A
class PerfectRocket:
	def __init__(A,target_lang):A.target_lang=target_lang;A.results={};A.failed_indices=set();A.lock=Lock();A.mirror_idx=0;A.sep=' @@@ ';A.br=' [n] '
	def _fetch_raw(A,text_batch):
		if not xbmc.Player().isPlaying():return''
		for G in range(len(LINGVA_INSTANCES)*2):
			if not xbmc.Player().isPlaying():break
			with A.lock:B=LINGVA_INSTANCES[A.mirror_idx];A.mirror_idx=(A.mirror_idx+1)%len(LINGVA_INSTANCES)
			try:
				C=f"{B}/api/v1/auto/{A.target_lang}/{urllib.parse.quote(text_batch)}";D=urllib.request.Request(C,headers={'User-Agent':'Mozilla/5.0'})
				with urllib.request.urlopen(D,timeout=7)as E:F=json.loads(E.read().decode('utf-8'));return F.get('translation','')
			except:time.sleep(.3)
		return''
	def _process_recursive(B,lines,start_offset):
		J='[n]';C=start_offset;A=lines
		if not A or not xbmc.Player().isPlaying():return[]
		K=B.sep.join([A.replace(_A,B.br).strip()for A in A]);L=B._fetch_raw(K);F=[A.strip()for A in L.split('@@@')if A.strip()]
		if len(F)==len(A):
			G=[]
			for M in F:D=M.replace(J,_A).replace('[N]',_A).replace('<br>',_A);D=_A.join([A.strip()for A in D.split(_A)if A.strip()]);G.append(smart_wrap(D))
			return G
		if len(A)>1 and xbmc.Player().isPlaying():E=len(A)//2;return B._process_recursive(A[:E],C)+B._process_recursive(A[E:],C+E)
		else:
			H=A[0]if isinstance(A,list)else A;I=B._fetch_raw(H.replace(_A,B.br))
			if I:return[smart_wrap(I.replace(J,_A))]
			else:
				with B.lock:B.failed_indices.add(C)
				return[H]
	def worker(A,start_idx,chunk):
		B=start_idx
		if not xbmc.Player().isPlaying():return
		C=A._process_recursive(chunk,B)
		with A.lock:
			for(D,E)in enumerate(C):A.results[B+D]=E
def run_translation(sub_addon_id):
	K=sub_addon_id;L=xbmcaddon.Addon(K)
	if L.getSetting('robot_activat')!='true':return
	V=['ro','en','es','fr','de','it','hu','pt','ru','tr','bg','el','pl','cs','nl']
	try:F=V[L.getSettingInt('subs_languages')]
	except:F='ro'
	G=xbmcvfs.translatePath('special://profile/addon_data/%s/'%K);M,W=xbmcvfs.listdir(G);N=[A for A in W if A.lower().endswith('.srt')and not(A.startswith('Google-')or A.startswith('Gemini-')or A.startswith('Lingva-'))]
	if not N:return
	O=N[0];X=os.path.join(G,O);Y=O.rsplit('.',1)[0];H='Lingva-{}.{}.srt'.format(Y,F);B=os.path.join(G,H)
	if uploader:
		Z=uploader.get_folder_grup();a=uploader.koofr_get_auth();b='https://app.koofr.net/dav/Koofr/Subtitrari/{}/{}'.format(Z,urllib.parse.quote(H))
		try:
			c=urllib.request.Request(b,method='GET',headers={'Authorization':a})
			with urllib.request.urlopen(c,timeout=10)as P:
				if P.getcode()==200:
					xbmc.executebuiltin('Notification("Cloud", "Subtitrare găsită!", 2000)')
					with xbmcvfs.File(B,'wb')as d:d.write(P.read())
					xbmc.Player().setSubtitles(B);return
		except:0
	try:
		h=time.time();Q=xbmcvfs.File(X);e=Q.read();Q.close();f=re.compile('(\\d+)\\r?\\n(\\d{2}:\\d{2}:\\d{2},\\d{3} --> \\d{2}:\\d{2}:\\d{2},\\d{3})\\r?\\n([\\s\\S]*?)(?=\\r?\\n\\r?\\n|$)');I=f.findall(e);C=[re.sub('<[^>]*>','',A[2]).strip()for A in I];D=PerfectRocket(F)
		def R(curr_count):
			if not xbmc.Player().isPlaying():return
			E=''
			with D.lock:
				for A in range(len(I)):F,G,K=I[A];H=D.results.get(A,C[A]);E+=f"{F}\n{G}\n{H}\n\n"
			with xbmcvfs.File(B,'w')as J:J.write(E)
			xbmc.Player().setSubtitles(B);xbmc.executebuiltin('Notification("Lingva", "Linii: {}/{}", 1200)'.format(curr_count,len(C)))
		A,J=0,len(C)
		for M in range(3):
			if A<J and xbmc.Player().isPlaying():S=C[A:A+20];D.worker(A,S);A+=len(S);R(A)
		T=20
		while A<J and xbmc.Player().isPlaying():
			U=[]
			for M in range(8):
				if A>=J or not xbmc.Player().isPlaying():break
				E=Thread(target=D.worker,args=(A,C[A:A+T]));U.append(E);E.start();A+=T
			for E in U:E.join()
			if xbmc.Player().isPlaying():R(A)
		if xbmc.Player().isPlaying()and uploader:Thread(target=uploader.upload_now,args=(B,H)).start()
	except Exception as g:xbmc.log(f"Robot Lingva Error: {str(g)}",xbmc.LOGERROR)