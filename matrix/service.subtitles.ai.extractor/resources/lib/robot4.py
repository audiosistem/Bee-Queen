_N='<[^>]*>'
_M='cloud_fallback'
_L='[,;:]\\s+|\\s+[–-]\\s+'
_K='[.?!…]+["”»)]?\\s+'
_J='DeepL-Auth-Key {}'
_I=':fx'
_H='utf-8'
_G='Authorization'
_F='text'
_E=None
_D=','
_C=':'
_B=False
_A='\n'
import xbmc,xbmcgui,xbmcvfs,xbmcaddon,os,re,json,urllib.parse,urllib.request,time,threading,random,sys,math,textwrap
from concurrent.futures import ThreadPoolExecutor,as_completed
from threading import Lock
keys_lock=Lock()
write_lock=Lock()
keys_in_use=set()
TRADUCERI_CACHE={}
STAT_TOTAL_CHARS=STAT_CONSUM_DEEPL=STAT_ECONOMIE=0
MAX_CHARS_PER_LINE=46
MAX_LINES=2
TARGET_CPS=17.5
MIN_GAP_SEC=.08
MIN_DURATION=1.4
MAX_EXTENSION=2.5
REMOVE_LINE1_COMMA=_B
STOP_WORDS={'ok','okay','yeah','yes','no','nah','yep','yup','oh','ah','wow','hey','ha','haha','huh','uh','um','mmm','hmm','oops','phew','shh','brrr','sigh','pant','gasp','laugh','sob','...','..','-','--'}
AD_PATTERNS=['www\\.[a-z0-9]+\\.[a-z]{2,}','https?://[^\\s]+','subtitles by|translated by','OpenSubtitles|Subscene','support us|donate','@[a-z0-9_]+']
addon_path=xbmcaddon.Addon().getAddonInfo('path')
for p in[os.path.join(addon_path,'lib'),os.path.join(addon_path,'resources','lib')]:
	if p not in sys.path:sys.path.append(p)
try:import uploader;xbmc.log('[DeepL_Robot_4] Uploader.py găsit și încărcat din /lib',xbmc.LOGINFO)
except Exception as e:uploader=_E;xbmc.log('[DeepL_Robot_4] EROARE Import Uploader: '+str(e),xbmc.LOGERROR)
def log(msg):xbmc.log('[DeepL_Robot_4] {}'.format(msg),xbmc.LOGINFO)
def notify(title,message,duration=3500):xbmc.executebuiltin('Notification("{}", "{}", {})'.format(title,message,duration))
def show_error_and_open_settings(sub_addon_id,message):
	if xbmcgui.Dialog().yesno('Eroare DeepL R4',message+'\nVrei să mergi la setări?'):xbmc.executebuiltin('Addon.OpenSettings({})'.format(sub_addon_id))
def _parse_time(ts):A,B,C=ts.split(_C);D,E=C.split(_D);return int(A)*3600+int(B)*60+int(D)+int(E)/1e3
def _format_time(seconds):
	B=seconds;C=int(round((B-int(B))*1000));A=int(B)
	if C==1000:A+=1;C=0
	return'{:02d}:{:02d}:{:02d},{:03d}'.format(A//3600,A%3600//60,A%60,C)
def _clean_end_punctuation(text,remove_line1_comma=_B):
	A=text.splitlines()
	if not A:return text
	if remove_line1_comma and len(A)==2:A[0]=re.sub(',$','',A[0]).strip()
	A[-1]=re.sub('(?<!\\.)\\.$|,$','',A[-1]).strip();return _A.join(A)
def _format_two_lines_smart(text):
	B=' '.join(text.split())
	if len(B)<=MAX_CHARS_PER_LINE:return B,_B
	E=textwrap.wrap(B,width=MAX_CHARS_PER_LINE,break_long_words=_B)
	if len(E)>MAX_LINES:return _A.join(E),True
	D=len(B)//2;G,H,A=len(B)-MAX_CHARS_PER_LINE,MAX_CHARS_PER_LINE,-1
	for I in[_K,_L]:
		for F in re.finditer(I,B):
			C=F.end()-1
			if G<=C<=H and(A==-1 or abs(C-D)<abs(A-D)):A=C
		if A!=-1:break
	if A==-1:
		for F in re.finditer('\\s+',B):
			C=F.start()
			if G<=C<=H and(A==-1 or abs(C-D)<abs(A-D)):A=C
	if A!=-1:return'{}\n{}'.format(B[:A].strip(),B[A:].strip()),_B
	return _A.join(E),_B
def _split_in_two_smart(text):
	A=text;C,G,H,B=len(A)//2,int(len(A)*.25),int(len(A)*.75),-1
	for I in[_K,_L]:
		for J in re.finditer(I,A):
			E=J.end()-1
			if G<=E<=H and(B==-1 or abs(E-C)<abs(B-C)):B=E
		if B!=-1:break
	if B==-1:F,D=A.rfind(' ',0,C),A.find(' ',C);B=D if F==-1 else F if D==-1 or C-F<=D-C else D
	return(A,'')if B<=0 else(A[:B].strip(),A[B:].strip())
def _split_recursive_safe(text,max_parts):
	D=max_parts;C=text;E,J=_format_two_lines_smart(C)
	if not J or D<=1:return[C]
	B,A=_split_in_two_smart(C)
	if not A or D==2:return[B,A]if A else[C]
	E,F=_format_two_lines_smart(B);E,G=_format_two_lines_smart(A)
	if F and not G:K,H=_split_in_two_smart(B);return[K,H,A]if H else[B,A]
	if G and not F:L,I=_split_in_two_smart(A);return[B,L,I]if I else[B,A]
	return[B,A]
def format_srt_content(srt_text):
	V='\n\n';U='end';T='-->';K='start';L=srt_text.lstrip('\ufeff').strip()
	if not L:return''
	D=[]
	for W in re.split('\\n\\s*\\n',L):
		E=W.splitlines()
		if len(E)<3 or T not in E[1]:continue
		X,Y=[A.strip()for A in E[1].split(T)];Z=_clean_end_punctuation(' '.join(E[2:]).strip(),_B);D.append({K:_parse_time(X),U:_parse_time(Y),_F:Z})
	F=[]
	for(M,H)in enumerate(D):
		B,A,I=H[K],H[U],H[_F];N=D[M+1][K]-MIN_GAP_SEC if M+1<len(D)else A+MAX_EXTENSION;O,G=max(MIN_DURATION,len(I)/TARGET_CPS),A-B
		if G<O and N>A:A=min(B+O,N,A+MAX_EXTENSION);G=A-B
		P,a=_format_two_lines_smart(I)
		if a:
			b=min(3,max(1,int((G+MIN_GAP_SEC)//(MIN_DURATION+MIN_GAP_SEC))));C=_split_recursive_safe(I,b)
			if len(C)>1:
				c,Q=sum(len(A)for A in C),G-MIN_GAP_SEC*(len(C)-1);R=[max(MIN_DURATION,Q*(len(A)/max(1,c)))for A in C];d=Q/sum(R);J=B
				for(e,(f,g))in enumerate(zip(C,[A*d for A in R])):S=A if e==len(C)-1 else J+g;F.append((J,S,_format_two_lines_smart(f)[0]));J=S+MIN_GAP_SEC
			else:F.append((B,A,P))
		else:F.append((B,A,P))
	h=['{}\n{} --> {}\n{}'.format(A,_format_time(B),_format_time(C),_clean_end_punctuation(D,REMOVE_LINE1_COMMA))for(A,(B,C,D))in enumerate(F,1)];return V.join(h)+V
def get_sorted_keys(all_keys,blacklist_path,chars_film):
	N='character_count';M='character_limit';L='https://api.deepl.com/v2/usage';K='https://api-free.deepl.com/v2/usage';H=int(chars_film*1.2);A=[];B=0;C=[A.strip()for A in all_keys if A.strip()and A!=_M]
	if C:
		log('Verificăm {} chei din setări...'.format(len(C)));random.shuffle(C)
		for D in C:
			O=K if D.endswith(_I)else L
			try:
				P=urllib.request.Request(O,headers={_G:_J.format(D)})
				with urllib.request.urlopen(P,timeout=6)as Q:
					I=json.loads(Q.read().decode(_H));E=int(I.get(M,0))-int(I.get(N,0))
					if E>500:A.append((D,E));B+=E;log('Sursă din setări: {}... ({} libere)'.format(D[:5],E))
					if B>=H:log('Total suficient din setări.');return A
			except:continue
	if B<H:
		log('Caractere insuficiente în setări. Apelăm la system_core (Koofr)...')
		try:
			import system_core as R;F=R.get_cloud_key()
			if F:
				S=K if F.endswith(_I)else L;T=urllib.request.Request(S,headers={_G:_J.format(F)})
				with urllib.request.urlopen(T,timeout=6)as U:
					J=json.loads(U.read().decode(_H));G=int(J.get(M,0))-int(J.get(N,0))
					if G>1000:A.append((F,G));B+=G;log('Cheie primită din Cloud și activată!')
		except Exception as V:log('Eroare la apelarea Cloud-ului: '+str(V))
	return A
def translate_deepl(texts_list,target_lang,api_key):
	C=texts_list;A=api_key
	if not C:return[]
	D='https://api-free.deepl.com/v2/translate'if A.endswith(_I)else'https://api.deepl.com/v2/translate';B=target_lang.upper()
	if B=='EN':B='EN-US'
	E={_F:C,'target_lang':B,'split_sentences':'nonewlines','preserve_formatting':True,'formality':'prefer_less','context':"Movie dialogue, informal street talk, use 'tu' not 'dumneavoastra'"}
	try:
		F=json.dumps(E).encode(_H);G={_G:_J.format(A),'Content-Type':'application/json'};H=urllib.request.Request(D,data=F,headers=G,method='POST')
		with urllib.request.urlopen(H,timeout=18)as I:J=json.loads(I.read().decode(_H));return[A.get(_F,'')for A in J.get('translations',[])]
	except Exception as K:log('Eroare cheie {}... : {}'.format(A[:5],str(K)));return
def process_batch_worker(batch,target_lang,keys_valide):
	K=batch;J='- '
	if not xbmc.Player().isPlaying():return _E,0
	global STAT_TOTAL_CHARS,STAT_CONSUM_DEEPL,STAT_ECONOMIE;A,D=[],[]
	for(U,(L,M,P))in enumerate(K):
		C=re.sub('\\s+',' ',re.sub(_N,'',P).strip())
		with keys_lock:STAT_TOTAL_CHARS+=len(C)
		if any(re.search(A,C,re.IGNORECASE)for A in AD_PATTERNS):
			with keys_lock:STAT_ECONOMIE+=len(C)
			A.append('');continue
		B=C.lstrip(J).rstrip(',. ')
		if not B:A.append('');continue
		if B in TRADUCERI_CACHE:
			A.append(TRADUCERI_CACHE[B])
			with keys_lock:STAT_ECONOMIE+=len(C)
		else:
			Q=re.sub('[^\\w\\s]','',B).lower().strip()
			if Q in STOP_WORDS:
				A.append(B)
				with keys_lock:STAT_ECONOMIE+=len(C)
			else:
				A.append(_E);D.append(B)
				with keys_lock:STAT_CONSUM_DEEPL+=len(B)
	E=[]
	if D:
		for(N,R)in keys_valide:
			if not xbmc.Player().isPlaying():break
			H=translate_deepl(D,target_lang,N)
			if H and len(H)==len(D):
				E=H
				for(F,S)in enumerate(E):TRADUCERI_CACHE[D[F]]=S
				break
			log('Cheia {}... s-a epuizat. Încercăm următoarea...'.format(N[:5]))
	I,O=0,''
	for F in range(len(A)):
		G=A[F]
		if G is _E:G=E[I]if E and I<len(E)else'';I+=1
		T=' '.join([A.strip().lstrip(J).strip()for A in str(G).replace(J,'').splitlines()if A.strip()])if G else'';L,M,R=K[F];O+='{}\n{}\n{}\n\n'.format(L,M,T)
	return O,0
def run_translation(sub_addon_id):
	q='Eroare';p='{} --> {}';o='&gt;';n='\\{[^\\}]+\\}';m='Dialogue:';l='api_key_r4_{}';X=' --> ';N=sub_addon_id;I='00:';D='.';J=xbmcaddon.Addon(N);E=xbmcvfs.translatePath('special://profile/addon_data/{}/'.format(N));Y=[J.getSetting(l.format(A)).strip()for A in range(1,6)if J.getSetting(l.format(A)).strip()];Z=os.path.join(E,'keys.txt')
	if xbmcvfs.exists(Z):
		try:
			with xbmcvfs.File(Z)as O:Y.extend([A.strip()for A in O.read().splitlines()if A.strip()])
		except:0
	r=list(set(Y))or[_M];s=['ro','en','es','fr','de','it','hu','pt','ru','tr','bg','el','pl','cs','nl']
	try:P=s[J.getSettingInt('subs_languages')]
	except:P='ro'
	t,u=xbmcvfs.listdir(E);a=[A for A in u if A.lower().endswith(('.srt','.ass'))and not A.startswith('DeepL-')]
	if not a:log('Nu am găsit niciun fișier SRT sau ASS în: '+E);return
	b=a[0];v=os.path.join(E,b);K='DeepL-{}.{}.srt'.format(b.rsplit(D,1)[0],P);F=os.path.join(E,K)
	if uploader:
		try:
			w=urllib.request.Request('https://app.koofr.net/dav/Koofr/Subtitrari/{}/{}'.format(uploader.get_folder_grup(),urllib.parse.quote(K)),method='GET',headers={_G:uploader.koofr_get_auth()})
			with urllib.request.urlopen(w,timeout=10)as c:
				if c.getcode()==200:
					notify('Cloud','Găsită în cloud! Descărcăm...',3000)
					with xbmcvfs.File(F,'wb')as Q:Q.write(c.read())
					xbmc.Player().setSubtitles(F);return
		except:0
	try:
		with xbmcvfs.File(v)as O:A=O.read()
		if'[Script Info]'in A or m in A:
			log('[DeepL/Kodi] S-a detectat format avansat .ASS. Se inițiază conversia internă...');d,e=[],1
			for f in A.splitlines():
				if f.strip().startswith(m):
					try:
						L=f.split(_D,9)
						if len(L)<10:continue
						x=re.sub(n,'',L[9].strip()).replace('\\N',_A).replace('\\n',_A)
						def g(t_str):
							A=t_str
							if A.count(_C)==1:A=I+A
							elif len(A.split(_C))==1:A='0'+A
							return A.replace(D,_D)+'0'if len(A.split(D)[-1])==2 else A.replace(D,_D)
						d.append('{}\n{} --> {}\n{}\n\n'.format(e,g(L[1].strip()),g(L[2].strip()),x));e+=1
					except:continue
			A=''.join(d).strip()
		if'WEBVTT'in A or'header'in A.lower()or o in A:
			for R in['(?i)WEBVTT\\b','(?i)header\\b','(?i).*?opensubtitles.*?\\n','(?i).*?\\.srt.*?\\n']:A=re.sub(R,'',A)
			A=A.replace(o,'>').replace('&lt;','<');A=_A.join([A.strip().replace(D,_D)if X in A else A.strip()for A in A.split(_A)]).strip()
		for(R,y)in[('</?c[^>]*>',''),('\\[/?br\\]',_A),('<br\\s*/?>',_A),(n,''),('</?(i|b|u|em|strong|font|span)[^>]*>',''),('\\[/?(i|b|u|font|color)[^\\]]*\\]','')]:A=re.sub(R,y,A,flags=re.IGNORECASE)
		z=re.findall('(\\d+)\\s*\\n((?:\\d{1,2}:)?\\d{2}:\\d{2}[.,]\\d{3} --> (?:\\d{1,2}:)?\\d{2}:\\d{2}[.,]\\d{3})[^\\n]*\\n([\\s\\S]*?)(?=\\n\\n|\\r?\\n\\r?\\n|$)',A);C=[]
		for(A0,S,T)in z:U=_A.join([A.strip()for A in T.splitlines()if A.strip()]);B=S.replace(D,_D).split(X);C.append((str(A0),p.format(B[0]if B[0].count(_C)==2 else I+B[0],B[1]if B[1].count(_C)==2 else I+B[1]),U))
		if not C:
			A1=re.findall('((?:\\d{1,2}:)?\\d{2}:\\d{2}[.,]\\d{3} --> (?:\\d{1,2}:)?\\d{2}:\\d{2}[.,]\\d{3})[^\\n]*\\n([\\s\\S]*?)(?=\\n\\n|\\r?\\n\\r?\\n|$)',A)
			for(A2,(S,T))in enumerate(A1):U=_A.join([A.strip()for A in T.splitlines()if A.strip()]);B=S.replace(D,_D).split(X);C.append((str(A2+1),p.format(B[0]if B[0].count(_C)==2 else I+B[0],B[1]if B[1].count(_C)==2 else I+B[1]),U))
		if not C:notify(q,'Format subtitrare invalid!');return
		M=sum(len(re.sub(_N,'',A[2]).strip())for A in C);log('Film curent: ~{} caractere estimate'.format(M));G=get_sorted_keys(r,os.path.join(E,'blacklist.json'),M);V=sum(A[1]for A in G)if G else 0
		if not G or V<int(M*1.1):show_error_and_open_settings(N,'FALIMENT CARACTERE!\nFilm: ~{}\nDisponibil: {}\nAdaugă chei noi în setări!'.format(M,V));return
		notify('DeepL Robot','Folosim {} surse ({} char)'.format(len(G),V),4000);W=[C[A:A+50]for A in range(0,len(C),50)];H,h={},0;A3=max(1,J.getSettingInt('max_workers_count_r4')+1)
		with ThreadPoolExecutor(max_workers=A3)as A4:
			i={A4.submit(process_batch_worker,B,P,G):A for(A,B)in enumerate(W)}
			for j in as_completed(i):
				if not xbmc.Player().isPlaying():break
				A5=i[j];k,t=j.result()
				if k:
					with write_lock:
						H[A5]=k
						if time.time()-h>3. or len(H)==len(W):
							A6=''.join([H[A]for A in sorted(H.keys())]);A7=format_srt_content(A6)
							with xbmcvfs.File(F,'w')as Q:Q.write(A7)
							if xbmc.Player().isPlaying():xbmc.Player().setSubtitles(F)
							h=time.time()
		if len(H)==len(W):
			notify('Succes','Traducere completă (Multi-Key)!')
			if uploader:threading.Thread(target=uploader.upload_now,args=(F,K)).start();log('Upload inițiat pentru: '+K)
	except Exception as A8:log('Eroare Critică Runner: '+str(A8));notify(q,'Vezi log-ul pentru detalii.')