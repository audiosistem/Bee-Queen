_F='ERROR_KEY'
_E='[,;:]\\s+|\\s+[–-]\\s+'
_D='[.?!…]+["”»)]?\\s+'
_C='text'
_B=False
_A='\n'
import xbmc,xbmcgui,xbmcvfs,xbmcaddon,os,sys,re,json,urllib.parse,urllib.request,html,threading,time,math,textwrap
try:from.import uploader
except:
	try:import uploader
	except:uploader=None
try:from.key import api_keys as backup_keys
except ImportError:
	try:import key;backup_keys=key.api_keys
	except:
		try:from.key import api_key as b_key;backup_keys=[b_key]
		except:backup_keys=[]
MAX_CHARS_PER_LINE=46
MAX_LINES=2
TARGET_CPS=17.5
MIN_GAP_SEC=.08
MIN_DURATION=1.4
MAX_EXTENSION=2.5
REMOVE_LINE1_COMMA=_B
def _parse_time(ts):A,B,C=ts.split(':');D,E=C.split(',');return int(A)*3600+int(B)*60+int(D)+int(E)/1e3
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
	for I in[_D,_E]:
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
	for I in[_D,_E]:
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
		X,Y=[A.strip()for A in E[1].split(T)];Z=_clean_end_punctuation(' '.join(E[2:]).strip(),_B);D.append({K:_parse_time(X),U:_parse_time(Y),_C:Z})
	F=[]
	for(M,H)in enumerate(D):
		B,A,I=H[K],H[U],H[_C];N=D[M+1][K]-MIN_GAP_SEC if M+1<len(D)else A+MAX_EXTENSION;O,G=max(MIN_DURATION,len(I)/TARGET_CPS),A-B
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
def translate_batch(texts,target_lang,api_key):
	A='utf-8'
	try:
		B='https://translation.googleapis.com/language/translate/v2?key='+api_key;C={'q':texts,'target':target_lang,'format':_C};D=json.dumps(C,ensure_ascii=_B).encode(A);E={'Content-Type':'application/json','User-Agent':'Mozilla/5.0'};F=urllib.request.Request(B,data=D,headers=E,method='POST')
		with urllib.request.urlopen(F,timeout=15)as G:H=json.loads(G.read().decode(A));return[html.unescape(A['translatedText'])for A in H['data']['translations']]
	except urllib.error.HTTPError:return _F
	except:return
def run_translation(sub_addon_id):
	o=' --> ';n='&gt;';m='\\{[^\\}]+\\}';l='Dialogue:';k='Eroare';Y=sub_addon_id;X='00:';D='.';E=xbmcaddon.Addon(Y)
	if E.getSetting('robot_activat')!='true':return
	B=[]
	for F in range(1,6):
		K=E.getSetting('api_key_r1_%d'%F)
		if K and K not in B:B.append(K)
	for L in backup_keys:
		if L and L not in B:B.append(L)
	if not B:
		if xbmcgui.Dialog().yesno(k,'Lipsa Chei API! Deschizi setarile?'):E.openSettings()
		return
	p=['ro','en','es','fr','de','it','hu','pt','ru','tr','bg','el','pl','cs','nl']
	try:M=p[E.getSettingInt('subs_languages')]
	except:M='ro'
	N=xbmcvfs.translatePath('special://profile/addon_data/%s/'%Y);q,r=xbmcvfs.listdir(N);Z=[A for A in r if A.lower().endswith(('.srt','.ass'))and not(A.startswith('Google-')or A.startswith('Gemini-')or A.startswith('Lingva-'))]
	if not Z:return
	a=Z[0];s=os.path.join(N,a);t=a.rsplit(D,1)[0];O='Google-{}.{}.srt'.format(t,M);G=os.path.join(N,O)
	if uploader:
		u=uploader.get_folder_grup();v=uploader.koofr_get_auth();w='https://app.koofr.net/dav/Koofr/Subtitrari/{}/{}'.format(u,urllib.parse.quote(O))
		try:
			x=urllib.request.Request(w,method='GET',headers={'Authorization':v})
			with urllib.request.urlopen(x,timeout=10)as b:
				if b.getcode()==200:
					xbmc.executebuiltin('Notification("Cloud", "Subtitrare găsită!", 2000)')
					with xbmcvfs.File(G,'wb')as y:y.write(b.read())
					xbmc.Player().setSubtitles(G);return
		except:0
	try:
		c=xbmcvfs.File(s);A=c.read();c.close()
		if'[Script Info]'in A or l in A:
			xbmc.log('[Google/Kodi] Conversie internă .ASS în .SRT...',xbmc.LOGINFO);d,e=[],1
			for f in A.splitlines():
				if f.strip().startswith(l):
					try:
						H=f.split(',',9)
						if len(H)<10:continue
						z=re.sub(m,'',H[9].strip()).replace('\\N',_A).replace('\\n',_A)
						def g(t_str):
							A=t_str
							if A.count(':')==1:A=X+A
							elif len(A.split(':'))==1:A='0'+A
							return A.replace(D,',')+'0'if len(A.split(D)[-1])==2 else A.replace(D,',')
						d.append('{}\n{} --> {}\n{}\n\n'.format(e,g(H[1].strip()),g(H[2].strip()),z));e+=1
					except:continue
			A=''.join(d).strip()
		if'WEBVTT'in A or'header'in A.lower()or n in A:
			for P in['(?i)WEBVTT\\b','(?i)header\\b','(?i).*?opensubtitles.*?\\n','(?i).*?\\.srt.*?\\n']:A=re.sub(P,'',A)
			A=A.replace(n,'>').replace('&lt;','<');A=_A.join([A.strip().replace(D,',')if o in A else A.strip()for A in A.split(_A)]).strip()
		for(P,A0)in[('</?c[^>]*>',''),('\\[/?br\\]',_A),('<br\\s*/?>',_A),(m,''),('</?(i|b|u|em|strong|font|span)[^>]*>',''),('\\[/?(i|b|u|font|color)[^\\]]*\\]','')]:A=re.sub(P,A0,A,flags=re.IGNORECASE)
		Q=re.findall('(\\d+)\\s*\\n((?:\\d{1,2}:)?\\d{2}:\\d{2}[.,]\\d{3} --> (?:\\d{1,2}:)?\\d{2}:\\d{2}[.,]\\d{3})[^\\n]*\\n([\\s\\S]*?)(?=\\n\\n|\\r?\\n\\r?\\n|$)',A)
		if not Q:A1=re.findall('((?:\\d{1,2}:)?\\d{2}:\\d{2}[.,]\\d{3} --> (?:\\d{1,2}:)?\\d{2}:\\d{2}[.,]\\d{3})[^\\n]*\\n([\\s\\S]*?)(?=\\n\\n|\\r?\\n\\r?\\n|$)',A);Q=[(str(A+1),B,C)for(A,(B,C))in enumerate(A1)]
		R=[]
		for(A2,S,A3)in Q:A4=_A.join([A.strip()for A in A3.splitlines()if A.strip()]);C=S.replace(D,',').split(o);A5=C[0]if C[0].count(':')==2 else X+C[0];A6=C[1]if C[1].count(':')==2 else X+C[1];R.append((str(A2),'{} --> {}'.format(A5,A6),A4))
		I=len(R);h,T,U='',80,0;xbmc.executebuiltin('Notification("Google", "Linii: 0/{}", 1500)'.format(I))
		for F in range(0,I,T):
			if not xbmc.Player().isPlaying():return
			i=R[F:F+T];j=[' '.join(re.sub('<[^>]*>','',A[2]).split())for A in i];J=None
			while U<len(B):
				V=translate_batch(j,M,B[U])
				if V==_F:U+=1;continue
				if V:J=V;break
				else:break
			if not J:
				if xbmcgui.Dialog().yesno(k,'Toate cheile au esuat! Mergi la setari?'):E.openSettings()
				return
			for(W,(A7,S,q))in enumerate(i):A8=' '.join(str(J[W]).split())if W<len(J)else j[W];h+='{}\n{}\n{}\n\n'.format(A7,S,A8)
			A9=format_srt_content(h)
			with xbmcvfs.File(G,'w')as AA:AA.write(A9)
			if xbmc.Player().isPlaying():xbmc.Player().setSubtitles(G)
			xbmc.executebuiltin('Notification("Google", "Linii: {}/{}", 1000)'.format(min(F+T,I),I))
		if xbmc.Player().isPlaying()and uploader:threading.Thread(target=uploader.upload_now,args=(G,O)).start()
	except Exception as AB:xbmc.log('Eroare Robot Google: '+str(AB),xbmc.LOGERROR)