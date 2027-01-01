_e='[Gemini] '
_d='expired'
_c='API key not valid'
_b='API_KEY_INVALID'
_a='replace'
_Z='application/json'
_Y='Content-Type'
_X='maxOutputTokens'
_W='generationConfig'
_V='contents'
_U='https://'
_T='.googleapis.com'
_S='generativelanguage'
_R='gemini-3-flash-preview'
_Q='gemini-3.1-flash-lite'
_P='gemini-3.5-flash-lite'
_O='gemini-4-helium'
_N='gemini-4-hydrogen'
_M='gemini-helium'
_L='[^\\w\\s]'
_K='thinkingLevel'
_J='thinkingConfig'
_I='parts'
_H='ro'
_G=False
_F=True
_E=','
_D='utf-8'
_C='text'
_B='\n'
_A=None
import xbmc,xbmcgui,xbmcvfs,xbmcaddon,os,sys,re,json,urllib.parse,urllib.request,urllib.error,html,time,threading
from concurrent.futures import ThreadPoolExecutor,as_completed
from threading import Lock
try:from.import uploader
except Exception:
	try:import uploader
	except Exception:uploader=_A
API_TIMEOUT=240
THINKING_LEVEL='off'
FIRST_BATCH_SIZE=150
NEXT_BATCH_SIZE=2000
MODEL_PREFERAT=[_M,_N,_O,_P,_Q,_R]
FIRST_BATCH_TIMEOUT=60
STOP_WORDS={'ok','okay','yeah','yes','no','nah','yep','yup','oh','ah','wow','hey','ha','haha','huh','uh','um','mmm','hmm','oops','phew','...','..','-','--'}
AD_PATTERNS=['www\\.[a-z0-9]+\\.[a-z]{2,}','https?://[^\\s]+','subtitles by|translated by','OpenSubtitles|Subscene','support us|donate','@[a-z0-9_]+']
PAUZA_DUPA_EROARE=3.
keys_lock=Lock()
write_lock=Lock()
keys_in_use=set()
DEAD_KEYS=set()
def notify(title,message,icon=xbmcgui.NOTIFICATION_INFO,duration=3000):xbmc.executebuiltin('Notification("{}", "{}", "{}", {})'.format(title,message,duration,icon))
def split_smart_long_line(text,max_chars=44):
	D=max_chars;A=text
	if not A or _B in A:return A
	M=len(re.sub('<[^>]+>','',A))
	if M<=D:return A
	H=re.search('\\s+-\\s*([A-ZĂÎȘȚÂa-zăîșțâ])',A)
	if H:
		C,B=A[:H.start()].strip(),A[H.start():].strip()
		if len(C)<=D and len(B)<=D:return C+_B+(B if B.startswith('-')else'- '+B)
	I=re.search('([.!?]+)\\s+',A)
	if I:
		C,B=A[:I.end(1)].strip(),A[I.end(1):].strip()
		if len(C)<=D and len(B)<=D:return C+_B+B
	if _E in A:
		F=len(A)//2;J=[A for(A,B)in enumerate(A)if B==_E]
		if J:
			K=min(J,key=lambda x:abs(x-F));C,B=A[:K+1].strip(),A[K+1:].strip()
			if len(C)<=D and len(B)<=D:return C+_B+B
	N={'în','la','pe','cu','de','din','un','o','și','sau','să','nu','ce','că','dar','iar','îi','le','ne','vă','se'};F=len(A)//2;E=-1
	for L in range(0,len(A)//2):
		for G in[F+L,F-L]:
			if 0<G<len(A)and A[G]==' ':
				O=A[:G].split()[-1].lower().strip('.,!?"\'-')
				if O not in N:E=G;break
		if E!=-1:break
	if E!=-1:return A[:E].strip()+_B+A[E:].strip()
	return A
try:from.key import api_keys as backup_keys
except ImportError:
	try:import key;backup_keys=key.api_keys
	except Exception:backup_keys=[]
def precheck_keys_on_carbon(all_keys):
	B=all_keys;C=[];A=[];H=_S+_T
	def I(idx,key):
		B=idx;A=key;E=_U+H+f"/v1beta/models/gemini-4-carbon:generateContent?key={A}";F=json.dumps({_V:[{_I:[{_C:'hi'}]}],_W:{_X:5,_J:{_K:'LOW'}}}).encode(_D)
		try:
			G=urllib.request.Request(E,data=F,headers={_Y:_Z},method='POST')
			with urllib.request.urlopen(G,timeout=6)as I:return B,A,I.getcode()
		except urllib.error.HTTPError as D:
			C=''
			try:C=D.read().decode(_D,errors=_a)
			except Exception:0
			if D.code==400 and(_b in C or _c in C or _d in C.lower()):return B,A,401
			return B,A,D.code
		except Exception:return B,A,503
	with ThreadPoolExecutor(max_workers=max(1,len(B)))as J:
		K=[J.submit(I,A+1,B)for(A,B)in enumerate(B)]
		for L in as_completed(K):
			D,E,F=L.result()
			if F in(400,401,403):DEAD_KEYS.add(E);A.append(f"K{D} (HTTP {F})")
			else:C.append((D,E))
	C.sort(key=lambda x:x[0]);M=[A for(B,A)in C]
	if A:G='Chei moarte: {} ({}/{} invalide)'.format(', '.join(A),len(A),len(B));xbmc.log(_e+G,xbmc.LOGERROR);notify('Chei Gemini Expirate',G,icon=xbmcgui.NOTIFICATION_ERROR,duration=5000)
	return M
def _build_prompt(target_lang,num_texts):E='style';D='diacritics';C='name';B=target_lang;H={_H:{C:'Romanian',D:'Use all Romanian diacritics correctly: ă, â, î, ș, ț.',E:'- Adapt profanity to strong but non-vulgar Romanian expressions.\n- "marry me" → "căsătorește-te cu mine"\n- "babe/honey" → "iubire", "dragoste", "iubi"\n- "baby" → "puiule"\n- "Oh my God" → "Doamne Dumnezeule"\n- "my treat" → "fac eu cinste"\n- Adapt threats stylistically: "Kill them" → "Elimină-i" (not "Ucide-i")\n- "lakh" = sută de mii, "crore" = zece milioane\n- "But" (conjunction) → "Dar" — NEVER leave "But" untranslated at sentence start\n'},'en':{C:'English',D:'',E:'- Use natural spoken American/British English.\n'}};F=H.get(B,{C:B.upper(),D:f"Use correct {B.upper()} characters and diacritics.",E:f"- Use natural, modern spoken {B.upper()}.\n"});A=F[C];G=F.get(D,'');I=F.get(E,'');return f'''**MISSION:**
You are a world-class expert in video subtitle localization and cultural adaptation.
Translate ALL subtitle texts below into natural, modern, impactful {A}.

**OUTPUT FORMAT (CRITICAL):**
- Return ONLY a valid JSON array of objects. No markdown, no code fences.
- Format strictly as: [{{"index": "ID", "text": "translated text"}}]
- You MUST return exactly {num_texts} items in the array.

**MULTILINGUAL SOURCE HANDLING:**
- The source text may be in ANY language. Identify and translate accurately into {A}.
- If a line contains bilingual duplicates (two languages at the same timestamp), translate the primary dialogue naturally into {A} without duplicating it.
- Preserve the original meaning 100%.

**STYLE AND TONE ({A.upper()}):**
- Sound natural, as if spoken by a talented actor in a contemporary {A} film.
- Use modern, spoken {A} — avoid rigid, literal translations.
- Adapt idioms and expressions to culturally equivalent {A} ones.
- Adapt profanity to strong but appropriate {A} expressions (not literal).
{I}
**FORMATTING RULES (STRICT):**
- Each line must NOT exceed 43 characters.
- If translation exceeds 43 chars, split logically across two lines with \\n.
- Dialogue lines starting with "-" must be followed by space + capital letter.
- NEVER output more than 2 text lines per subtitle block.
- Translate descriptive sound effects in brackets/parentheses naturally into {A} keeping the brackets (e.g., "[sighs]" -> "[oftează]", "[door slams]" -> "[ușa se trântește]").
{f"- {G}"if G else""}
- Final output must be grammatically flawless.

**STRICT 1-TO-1 INDEX PRESERVATION:**
- Do NOT skip, delete, or omit ANY index from the input array.
- Keep proper names, numbers, and music symbols (♪) intact. Never invent unrelated sentences.

**CRITICAL ANTI-SHIFTING RULES:**
- Text from input index X MUST remain in output index X.
- If a single sentence is broken across two indices, translate the broken parts EXACTLY where they are. Do NOT combine them.'''
def translate_gemini(texts_dict,target_lang,api_key,model_name,timeout=API_TIMEOUT,thinking_level=THINKING_LEVEL):
	X='STRING';U=model_name;T=target_lang;N=thinking_level;M=texts_dict;L='response';K='type';H='BLOCK_NONE';G='threshold';F='category';E='index';D='error';C='code';Y=_S+_T;Z=_U+Y+f"/v1beta/models/{U}:generateContent?key={api_key}";a=_build_prompt(T,len(M));b=f"\n\n**TRANSLATION RULE:**\nTranslate all spoken dialogue and text naturally into {T}. Keep proper names, numbers, and music symbols (♪) intact. NEVER invent unrelated or nonsensical sentences.";c=a+b;d=[{E:str(A),_C:B}for(A,B)in M.items()];O={'temperature':.35,_X:65536,'response_mime_type':_Z,'responseSchema':{K:'ARRAY','items':{K:'OBJECT','properties':{E:{K:X},_C:{K:X}},'required':[E,_C]}}};I=U.lower()
	if'helium'in I or'hydrogen'in I or'neon'in I:O[_J]={_K:'LOW'}
	elif I.startswith('gemini-3')and N and str(N).lower()not in('off','none'):O[_J]={_K:str(N).upper()}
	e=json.dumps(d,ensure_ascii=_G);f=f"{c}\n\nDATA TO TRANSLATE (JSON FORMAT):\n{e}";g={_V:[{'role':'user',_I:[{_C:f}]}],_W:O,'safetySettings':[{F:'HARM_CATEGORY_HARASSMENT',G:H},{F:'HARM_CATEGORY_HATE_SPEECH',G:H},{F:'HARM_CATEGORY_SEXUALLY_EXPLICIT',G:H},{F:'HARM_CATEGORY_DANGEROUS_CONTENT',G:H},{F:'HARM_CATEGORY_CIVIC_INTEGRITY',G:H}]};B={L:_A,D:_A,C:0}
	def h():
		try:
			F=json.dumps(g,ensure_ascii=_G).encode(_D);G=urllib.request.Request(Z,data=F,headers={_Y:'application/json; charset=utf-8'},method='POST')
			with urllib.request.urlopen(G,timeout=timeout)as H:B[L]=H.read().decode(_D)
		except urllib.error.HTTPError as A:
			E=''
			try:E=A.read().decode(_D,errors=_a)[:300]
			except Exception:E=str(A)
			B[D]=E
			if A.code==400 and(_b in E or _c in E or _d in E.lower()):B[C]=401
			else:B[C]=A.code
		except Exception as A:B[D]='{}: {}'.format(type(A).__name__,A)
	P=threading.Thread(target=h,daemon=_F);P.start()
	while P.is_alive():
		P.join(timeout=1.)
		if not xbmc.Player().isPlaying():return _A,-1
	if B[C]>0:xbmc.log('Eroare HTTP {} de la API: {}'.format(B[C],B[D]),xbmc.LOGERROR);return _A,B[C]
	if not B[L]:return _A,0
	try:Q=json.loads(B[L])
	except Exception:return _A,0
	if D in Q:return _A,Q[D].get(C,0)
	V=Q.get('candidates',[])
	if not V:return _A,0
	W=V[0]
	if W.get('finishReason')in('SAFETY','PROHIBITED_CONTENT','RECITATION'):return _A,0
	A=_A
	try:
		J=W.get('content',{}).get(_I,[])
		if isinstance(J,list):
			for R in J:
				if _C in R and not R.get('thought'):A=R[_C];break
			if not A and len(J)>0:A=J[-1].get(_C,'')
	except Exception:return _A,0
	if not A:return _A,0
	A=A.strip()
	if A.startswith('```'):A=re.sub('^```(?:json)?\\n|\\n```$','',A).strip()
	A=re.sub('[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f]','',A);A=re.sub(',\\s*([\\]}])','\\1',A)
	try:i=json.loads(A,strict=_G);return{str(A[E]):str(A[_C])for A in i if isinstance(A,dict)and E in A and _C in A},0
	except Exception as j:
		S=re.findall('["\\\']?index["\\\']?\\s*:\\s*["\\\'](\\d+)["\\\']\\s*,\\s*["\\\']?text["\\\']?\\s*:\\s*"((?:[^"\\\\]|\\\\.)*)"',A)
		if S:xbmc.log(f"[Gemini] JSON parțial recuperat: {len(S)}/{len(M)} linii salvate.",xbmc.LOGWARNING);return{A:B.replace('\\n',_B).replace('\\"','"')for(A,B)in S},0
		xbmc.log('JSON Parse Error: {}'.format(j),xbmc.LOGERROR);return _A,-2
def _validate_translation_quality(to_translate,result,target_lang,un_retry,but_retry):
	I=to_translate;F=but_retry;E=un_retry;J={str(A):str(B).strip()for(A,B)in result.items()};K={};B=[];G=_G;H=_G
	for(M,D)in I.items():
		A=str(M)
		if A not in J:B.append(A);continue
		C=J[A]
		if not C and len(D.strip())>10:xbmc.log(f"[Gemini] [Validare] Text gol la [{A}]: '{D[:30]}'",xbmc.LOGWARNING);B.append(A);continue
		N=re.sub('\\[[^\\]]*\\]','',D);O=re.findall('\\b[a-z]{3,}\\b',N);L=re.sub(_L,'',D).lower().strip();P=re.sub(_L,'',C).lower().strip()
		if len(O)>=2 and len(L)>10 and L==P and E<2:xbmc.log(f"[Gemini] [Validare] Linie netradusă la [{A}]: '{D[:35]}'",xbmc.LOGWARNING);B.append(A);G=_F;continue
		if target_lang==_H and C:
			Q=re.sub('^[\\s\\-♪]+','',C)
			if re.match('^But\\b',Q,re.IGNORECASE)and F<2:xbmc.log(f"[Gemini] [Validare] 'But' rămas în RO la [{A}]: '{C[:35]}'",xbmc.LOGWARNING);B.append(A);H=_F;continue
		K[A]=C
	if B and len(B)==len(I)and not G and not H:xbmc.log(f"[Gemini] [Validare] Indici lipsă ({len(B)}): {B[:5]}",xbmc.LOGWARNING)
	if G:E+=1
	if H:F+=1
	return K,B,E,F
def process_batch_worker(batch,target_lang,all_keys,timeout_current,models_override=_A):
	R=models_override;Q=target_lang;K=all_keys;J=batch
	if not xbmc.Player().isPlaying():return _A,0,''
	L,G={},{}
	for(C,S,a)in J:
		D=re.sub('\\s+',' ',re.sub('<[^>]*>','',a)).strip()
		if any(re.search(A,D,re.IGNORECASE)for A in AD_PATTERNS):G[str(C)]='';continue
		if D and re.fullmatch('[♪♫\\s\\-]+',D):G[str(C)]=D;continue
		b=re.sub(_L,'',D).lower().strip()
		if b in STOP_WORDS:G[str(C)]=D;continue
		L[str(C)]=D
	if not L:return''.join(f"{A}\n{B}\n{G.get(str(A),"")}\n\n"for(A,B,C)in J),1,'Skipped'
	T={};E=dict(L);U,V=0,0;c=R if R is not _A else MODEL_PREFERAT
	for H in c:
		if not xbmc.Player().isPlaying():return _A,0,''
		I=set()
		while _F:
			if not xbmc.Player().isPlaying():break
			F,A=_A,_A
			with keys_lock:
				M=[A for(A,B)in enumerate(K)if B not in DEAD_KEYS]
				if not M:xbmc.log('[Gemini] TOATE cheile API sunt invalide (401/403)!',xbmc.LOGERROR);return _A,-99,'ALL_KEYS_DEAD'
				if all(A in I for A in M):break
				for N in M:
					O=K[N]
					if O not in keys_in_use and N not in I:F=O;keys_in_use.add(O);A=N+1;break
			if not F or A is _A:time.sleep(1.);continue
			try:
				B=0
				for d in range(2):
					if not xbmc.Player().isPlaying():return _A,0,''
					W,B=translate_gemini(E,Q,F,H,timeout=timeout_current)
					if W:
						e,X,U,V=_validate_translation_quality(E,W,Q,U,V);T.update(e)
						if not X:E.clear();break
						E={A:E[A]for A in X};B=-2
					if B not in(-1,-2,503):break
					if d==0:
						if B==-2:xbmc.log(f"[Gemini] Reîncercare pe loc ({len(E)} linii rămase) {H} (K{A})...",xbmc.LOGWARNING)
						time.sleep(2.)
						if not xbmc.Player().isPlaying():return _A,0,''
				if not E:
					Y=''
					for(C,S,f)in J:P=T.get(str(C),G.get(str(C),f));P=split_smart_long_line(str(P).strip(),max_chars=44);g=_B.join(A.strip()for A in P.splitlines()if A.strip());Y+=f"{C}\n{S}\n{g}\n\n"
					return Y,A,f"{H} (K{A})"
				if B==-1:return _A,0,''
				if B in(401,403):
					with keys_lock:h=F in DEAD_KEYS;DEAD_KEYS.add(F);i,j=len(DEAD_KEYS),len(K)
					if not h:Z=f"Cheia K{A} este moartă (HTTP {B})! ({i}/{j} moarte)";xbmc.log(_e+Z,xbmc.LOGERROR);notify('Cheie Gemini Invalidă',Z,icon=xbmcgui.NOTIFICATION_ERROR,duration=4500)
					I.add(A-1);continue
				xbmc.log(f"[Gemini] Modelul {H} a eșuat pe K{A} (Cod {B}). Schimbăm cheia...",xbmc.LOGWARNING);I.add(A-1);time.sleep(2. if B in(429,503)else .5)
			finally:
				if F is not _A:
					with keys_lock:keys_in_use.discard(F)
		xbmc.log(f"[Gemini] Toate cheile au eșuat pentru {H}. Trecem la următorul model...",xbmc.LOGWARNING);time.sleep(1.)
	return _A,0,''
def run_translation(sub_addon_id,mode='fast'):
	A6='[a-zA-Z]';A5='\\{[^\\}]+\\}';A4='Dialogue:';l=' --> ';k='Toate Cheile Gemini sunt Moarte';Y=sub_addon_id;X='wb';K=':';I='.';global MODEL_PREFERAT,FIRST_BATCH_TIMEOUT;global FIRST_BATCH_SIZE,NEXT_BATCH_SIZE,THINKING_LEVEL;DEAD_KEYS.clear();Q=[_P,_Q,_R];A7=[_O,_N,_M]
	try:E=xbmcaddon.Addon(Y)
	except Exception as Z:xbmc.log('Nu pot accesa addon {}: {}'.format(Y,Z),xbmc.LOGERROR);return
	if E.getSetting('robot_activat')!='true':return
	try:m=E.getSettingInt('max_workers_count')+1
	except Exception:m=1
	A8=[E.getSetting('api_key_r3_{}'.format(A))for A in range(1,6)];a=list(dict.fromkeys([A for A in A8 if A]+backup_keys))
	if not a:
		if xbmcgui.Dialog().yesno('Eroare Gemini','Lipsă Chei API! Mergi la setări?'):E.openSettings()
		return
	b=len(a);J=precheck_keys_on_carbon(a)
	if not J:
		if xbmcgui.Dialog().yesno(k,'Toate cele {} chei API din setări au expirat sau sunt invalide (400/401/403).\n\nVrei să deschizi setările pentru a introduce chei noi?'.format(b)):E.openSettings()
		return
	A9=[_H,'en','es','fr','de','it','hu','pt','ru','tr','bg','el','pl','cs','nl']
	try:L=A9[E.getSettingInt('subs_languages')]
	except Exception:L=_H
	c=xbmcvfs.translatePath('special://profile/addon_data/{}/'.format(Y));_,AA=xbmcvfs.listdir(c);n=[A for A in AA if A.lower().endswith(('.srt','.ass'))and not(A.startswith('Google-')or A.startswith('Gemini-')or A.startswith('Lingva-'))]
	if not n:return
	o=n[0];AB=os.path.join(c,o);AC=o.rsplit(I,1)[0];d='Gemini-{}.{}.srt'.format(AC,L);D=os.path.join(c,d)
	if uploader:
		AD=uploader.get_folder_grup();AE=uploader.koofr_get_auth();AF='https://app.koofr.net/dav/Koofr/Subtitrari/{}/{}'.format(AD,urllib.parse.quote(d))
		try:
			AG=urllib.request.Request(AF,method='GET',headers={'Authorization':AE})
			with urllib.request.urlopen(AG,timeout=10)as p:
				if p.getcode()==200:
					notify('Cloud','Subtitrare găsită! Descărcăm...',duration=2000)
					with xbmcvfs.File(D,X)as AH:AH.write(p.read())
					xbmc.Player().setSubtitles(D);return
		except Exception:0
	try:
		with xbmcvfs.File(AB,'rb')as AI:R=AI.read()
		if isinstance(R,bytes):
			try:A=R.decode(_D)
			except Exception:A=R.decode('latin-1',errors='ignore')
		else:A=str(R)
		if'[Script Info]'in A or A4 in A:
			AJ=A.splitlines();q=[];r=1
			for S in AJ:
				if S.strip().startswith(A4):
					try:
						T=S.split(_E,9)
						if len(T)<10:continue
						AK=T[1].strip();AL=T[2].strip();M=T[9].strip();M=re.sub(A5,'',M);M=M.replace('\\N',_B).replace('\\n',_B)
						def s(t_str):
							A=t_str
							if A.count(K)==1:A=f"00:{A}"
							elif len(A.split(K))==1:A=f"0{A}"
							return A.replace(I,_E)+'0'if len(A.split(I)[-1])==2 else A.replace(I,_E)
						AM=s(AK);AN=s(AL);q.append(f"{r}\n{AM} --> {AN}\n{M}\n\n");r+=1
					except Exception:continue
			A=''.join(q).strip()
		if'WEBVTT'in A or'header'in A.lower()or'&gt;'in A:
			A=re.sub('(?i)WEBVTT\\b','',A);A=re.sub('(?i)header\\b','',A);A=re.sub('(?i).*?opensubtitles.*?\\n','',A);A=re.sub('(?i).*?\\.srt.*?\\n','',A);A=A.replace('&gt;','>').replace('&lt;','<');AO=A.split(_B);t=[]
			for S in AO:
				U=S.strip()
				if l in U:U=U.replace(I,_E)
				t.append(U)
			A=_B.join(t).strip()
		A=re.sub('</?c[^>]*>','',A,flags=re.IGNORECASE);A=re.sub('\\[/?br\\]',_B,A,flags=re.IGNORECASE);A=re.sub('<br\\s*/?>',_B,A,flags=re.IGNORECASE);A=re.sub(A5,'',A);A=re.sub('</?(i|b|u|em|strong|font|span)[^>]*>','',A,flags=re.IGNORECASE);A=re.sub('\\[/?(i|b|u|font|color)[^\\]]*\\]','',A,flags=re.IGNORECASE);AP=re.findall('(\\d+)\\s*\\n((?:\\d{1,2}:)?\\d{2}:\\d{2}[.,]\\d{3} --> (?:\\d{1,2}:)?\\d{2}:\\d{2}[.,]\\d{3})[^\\n]*\\n([\\s\\S]*?)(?=\\n\\n|\\r?\\n\\r?\\n|$)',A);C=[]
		for(u,G,e)in AP:H=_B.join([A.strip()for A in e.splitlines()if A.strip()]);B=G.replace(I,_E).split(l);f=B[0]if B[0].count(K)==2 else f"00:{B[0]}";g=B[1]if B[1].count(K)==2 else f"00:{B[1]}";C.append((str(u),f"{f} --> {g}",H))
		if not C:
			AQ=re.findall('((?:\\d{1,2}:)?\\d{2}:\\d{2}[.,]\\d{3} --> (?:\\d{1,2}:)?\\d{2}:\\d{2}[.,]\\d{3})[^\\n]*\\n([\\s\\S]*?)(?=\\n\\n|\\r?\\n\\r?\\n|$)',A)
			for(AR,(G,e))in enumerate(AQ):H=_B.join([A.strip()for A in e.splitlines()if A.strip()]);B=G.replace(I,_E).split(l);f=B[0]if B[0].count(K)==2 else f"00:{B[0]}";g=B[1]if B[1].count(K)==2 else f"00:{B[1]}";C.append((str(AR+1),f"{f} --> {g}",H))
		F=[]
		for(u,G,H)in C:
			if F and F[-1][1]==G:
				AS=F[-1][2];AT=bool(re.search(A6,AS));AU=bool(re.search(A6,H))
				if not AT and AU:F[-1]=F[-1][0],G,H
				continue
			F.append((str(len(F)+1),G,H))
		C=F;N=len(C)
		if N==0:return
		MODEL_PREFERAT=list(Q);h=C[:FIRST_BATCH_SIZE];notify('Gemini Rapid','Traduc primele {} linii pentru pornire instant...'.format(len(h)),duration=2500);O,AV,AW=process_batch_worker(h,L,J,45)
		if O and xbmc.Player().isPlaying():
			with xbmcvfs.File(D,X)as i:i.write(O.encode(_D))
			xbmc.Player().setSubtitles(D);notify('⚡ Start Rapid','Primele {} linii gata ({})! Se traduce tot filmul HQ...'.format(len(h),AW.split(' ')[0]),duration=3000)
		elif AV==-99 or len(DEAD_KEYS)>=len(J):
			if xbmcgui.Dialog().yesno(k,'Toate cele {} chei API au dat eroare (400/401/403).\n\nDeschizi setările pentru chei noi?'.format(b)):E.openSettings()
			return
		if not xbmc.Player().isPlaying():return
		MODEL_PREFERAT=list(A7)+list(Q);P=threading.Event()
		def AX():
			if not O:return
			E=O;A=FIRST_BATCH_SIZE
			while A<N and xbmc.Player().isPlaying():
				if P.wait(timeout=300):return
				if not xbmc.Player().isPlaying():return
				B=C[A:A+150]
				if not B:return
				xbmc.log('[Gemini] ⏱️ HQ încă lucrează -> traduc rapid liniile {}-{}...'.format(A+1,A+len(B)),xbmc.LOGINFO);F,I,G=process_batch_worker(B,L,J,45,models_override=list(Q))
				if F and not P.is_set()and xbmc.Player().isPlaying():
					E+=F;A+=len(B)
					with write_lock:
						if not P.is_set():
							with xbmcvfs.File(D,X)as H:H.write(E.encode(_D))
							xbmc.Player().setSubtitles(D);notify('⚡ Extindere Rapidă (+{})'.format(len(B)),'Acoperit până la linia {} ({})...'.format(A,G.split(' ')[0]),duration=3500)
				else:break
		if N>FIRST_BATCH_SIZE and O:threading.Thread(target=AX,daemon=_F).start()
		v=[C]if N<=2200 else[C[A:A+2000]for A in range(0,N,2000)];V={};w=set();x=_G
		try:
			with ThreadPoolExecutor(max_workers=m)as AY:
				j={AY.submit(process_batch_worker,B,L,J,API_TIMEOUT):A for(A,B)in enumerate(v)}
				for y in as_completed(j):
					if not xbmc.Player().isPlaying():break
					AZ=j[y];z,Aa,W=y.result()
					if z:
						with write_lock:
							V[AZ]=z
							if W:w.add(W)
							A0=W.split(' ')[0]if W else''
							if A0 in Q and not x and xbmc.Player().isPlaying():x=_F;notify('Gemini Fallback Rapid','Helium & Hydrogen au eșuat. Tradus cu {}!'.format(A0),duration=4500)
					else:
						if Aa==-99 or len(DEAD_KEYS)>=len(J):
							for Ab in j:Ab.cancel()
							if xbmcgui.Dialog().yesno(k,'Toate cele {} chei API au expirat.\n\nDeschizi setările?'.format(b)):E.openSettings()
							return
						break
			if not xbmc.Player().isPlaying():return
			if len(V)==len(v):
				P.set();Ac=''.join([V[A]for A in sorted(V.keys())])
				with write_lock:
					with xbmcvfs.File(D,X)as i:i.write(Ac.encode(_D))
					if xbmc.Player().isPlaying():xbmc.Player().setSubtitles(D)
				A1=', '.join(sorted(w));A2=len(DEAD_KEYS);A3=' | ⚠️ {} chei moarte'.format(A2)if A2>0 else'';notify('🏆 Subtitrare HQ Completă','Rescrisă cu: {}{}'.format(A1,A3),duration=6000);xbmc.log('🏆 Subtitrare HQ Completă (rescrisă): {}{}'.format(A1,A3),xbmc.LOGINFO)
				if uploader:threading.Thread(target=uploader.upload_now,args=(D,d),daemon=_F).start()
			else:xbmc.log('[Gemini] Etapa 2 HQ nu s-a finalizat complet; rămâne activă subtitrarea rapidă inițială.',xbmc.LOGWARNING)
		finally:P.set()
	except Exception as Z:xbmc.log('Eroare Critica Robot Gemini: '+str(Z),xbmc.LOGERROR)