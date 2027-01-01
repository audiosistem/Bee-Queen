_Ap='Vietnameză (VI)'
_Ao='Ucraineană (UK)'
_An='Turcă (TR)'
_Am='Suedeză (SV)'
_Al='Spaniolă (ES)'
_Ak='Slovacă (SK)'
_Aj='Sârbă (SR)'
_Ai='Rusă (RU)'
_Ah='Portugheză (PT)'
_Ag='Poloneză (PL)'
_Af='Olandeză (NL)'
_Ae='Norvegiană (NO)'
_Ad='Maghiară (HU)'
_Ac='Japoneză (JA)'
_Ab='Italiană (IT)'
_Aa='Indoneziană (ID)'
_AZ='Hindi (HI)'
_AY='Greacă (EL)'
_AX='Germană (DE)'
_AW='Franceză (FR)'
_AV='Finlandeză (FI)'
_AU='Ebraică (HE)'
_AT='Daneză (DA)'
_AS='Croată (HR)'
_AR='Coreeană (KO)'
_AQ='Chineză (ZH)'
_AP='Cehă (CS)'
_AO='Bulgară (BG)'
_AN='Arabă (AR)'
_AM='Albaneză (SQ)'
_AL='Engleză (EN)'
_AK='Română (RO)'
_AJ='SRT_START\n'
_AI='application/octet-stream'
_AH='Content-Type'
_AG=b'\x1aE\xdf\xa3'
_AF='bytes={0}-{1}'
_AE='alternatives'
_AD='multi'
_AC='tracks'
_AB='file_size'
_AA='headers'
_A9='{0}\n{1} --> {2}\n{3}'
_A8='Token '
_A7='Authorization'
_A6='deepgram.com'
_A5='RESULT_FILE'
_A4='RESULT_SRT'
_A3='stco'
_A2='Range'
_A1='container'
_A0='channels'
_z='es'
_y='sr'
_x='ru'
_w='pt'
_v='pl'
_u='hu'
_t='ja'
_s='it'
_q='id'
_p='hi'
_o='fi'
_n='he'
_m='da'
_l='hr'
_k='ko'
_j='bg'
_h='ar'
_g='rb'
_f='codec'
_e='priv'
_d=b'OggS'
_c='sk'
_b='nl'
_a='el'
_Z='de'
_Y='fr'
_X='zh-CN'
_W='cs'
_V='en'
_U='http://'
_T='>I'
_S='\x00'
_R='unk'
_Q='\n\n'
_P='\n'
_O='no'
_N='ignore'
_M='utf-8'
_L='index'
_K='name'
_J=.0
_I=b''
_H='lang'
_G='https://'
_F='ro'
_E='type'
_D='big'
_C=False
_B=True
_A=None
import os,re,time,struct,threading,urllib.parse,requests,xbmc,xbmcvfs,xbmcaddon,xbmcgui,zlib
USER_AGENT='Mozilla/5.0 (Windows NT 10.0; Win64; x64) Kodi/21.0'
PURE_PROBE_CACHE={}
_MONITOR=xbmc.Monitor()
_CANCEL_EVENT=threading.Event()
def cancel_extraction():_CANCEL_EVENT.set()
def reset_cancel():_CANCEL_EVENT.clear()
def _is_aborted():return _CANCEL_EVENT.is_set()or _MONITOR.abortRequested()
def get_deepgram_key():
	try:return xbmcaddon.Addon().getSetting('deepgram_api_key').strip()
	except Exception:return''
def get_deepgram_balance_text(dg_key):
	I='Cheie OK';B=dg_key
	if not B:return'Lipsă cheie!'
	try:
		C='api.'+_A6;D={_A7:_A8+B};A=requests.get(_G+C+'/v1/projects',headers=D,timeout=6)
		if A.status_code==401:return'EROARE: Cheie invalidă!'
		if A.status_code==200:
			E=A.json().get('projects',[])
			if E:
				J=E[0]['project_id'];F=requests.get(_G+C+'/v1/projects/'+J+'/balances',headers=D,timeout=6)
				if F.status_code==200:
					G=F.json().get('balances',[])
					if G:H=float(G[0].get('amount',_J));K=int(H/.26);return'Credit: {0:.2f}$ (~{1}h)'.format(H,K)
		return I
	except Exception:return I
def format_srt_time(seconds):
	A=seconds
	if A<0:A=_J
	C=int(A//3600);D=int(A%3600//60);E=int(A%60);B=int(round((A-int(A))*1000))
	if B>=1000:B=999
	return'{0:02d}:{1:02d}:{2:02d},{3:03d}'.format(C,D,E,B)
def build_clean_srt_from_words(res_json,max_chars_per_line=42,max_lines=2):
	Y='end';X='start';W='word';T='punctuated_word';L=max_chars_per_line
	try:Z=res_json.get('results',{}).get(_A0,[]);N=Z[0][_AE][0].get('words',[])
	except Exception:N=[]
	if not N:return''
	a=L*max_lines;O=[];C=[];P=0
	for H in N:
		Q=(H.get(T)or H.get(W,'')).strip()
		if not Q:continue
		U=len(Q)+(1 if C else 0);b=C and C[-1].get(T,'').endswith(('.','?','!'));c=C and H[X]-C[-1][Y]>.4
		if C and(P+U>a or b or c):O.append(C);C=[H];P=len(Q)
		else:C.append(H);P+=U
	if C:O.append(C)
	B=[]
	for R in O:
		I=float(R[0][X]);J=float(R[-1][Y]);A=' '.join((A.get(T)or A.get(W,'')).strip()for A in R);A=re.sub('[^\\x00-\\x7F\\u00C0-\\u024F\\u0400-\\u04FF\\s.,!?\\\'"-]','',A).strip()
		if not A:continue
		K=max(1.25,min(6.,len(A)*.065))
		if J-I<K:J=I+K
		B.append([I,J,A])
	S=.08
	for D in range(len(B)):
		F,E,d=B[D];K=max(1.25,min(6.,len(d)*.065))
		if D<len(B)-1:
			M=B[D+1][0]
			if E>M-S:E=M-S
		if E-F<K and D>0:e=B[D-1][1];f=K-(E-F);g=min(.25,f,max(_J,F-(e+S)));F-=g
		if D<len(B)-1:
			M=B[D+1][0]
			if E<=F+.25:
				E=max(F+.35,M-.02)
				if B[D+1][0]<=E:B[D+1][0]=E+.02
		B[D][0]=F;B[D][1]=E
	V=[]
	for(h,(I,J,A))in enumerate(B,start=1):
		if len(A)>L:
			i=len(A)//2;G=A.find(' ',i)
			if G==-1 or G>L+8:G=A.rfind(' ',0,L+1)
			if G!=-1:A=A[:G].strip()+_P+A[G+1:].strip()
		V.append(_A9.format(h,format_srt_time(I),format_srt_time(J),A))
	return _Q.join(V)+_Q
def _parse_kodi_url(raw_url):
	A=raw_url;B={'User-Agent':USER_AGENT,'Referer':'https://real-debrid.com'}
	if'|'in A:
		D,E=A.split('|',1)
		for C in E.split('&'):
			if'='in C:F,G=C.split('=',1);B[urllib.parse.unquote(F)]=urllib.parse.unquote(G)
		return D,B
	return A,B
def _parse_aac_config(codec_private):
	A=codec_private
	if len(A)>=2:B,C=A[0],A[1];D=B>>3&31;E=(B&7)<<1|C>>7&1;F=C>>3&15;return max(0,D-1),E,F
	return 1,3,2
def _make_adts_header(frame_len,profile,sr_idx,channels):B=channels;A=frame_len+7;return bytes([255,241,(profile&3)<<6|(sr_idx&15)<<2|B>>2&1,(B&3)<<6|A>>11&3,A>>3&255,(A&7)<<5|31,252])
class _SimpleOggOpusMuxer:
	_CRC_TABLE=[]
	for _i in range(256):
		_r=_i<<24
		for _ in range(8):_r=(_r<<1^79764919 if _r&2147483648 else _r<<1)&4294967295
		_CRC_TABLE.append(_r)
	def __init__(A,codec_private):B=codec_private;A.out=bytearray();A.serial=305419896;A.seq=0;A.granule=0;C=B if B.startswith(b'OpusHead')else b'OpusHead\x01\x028\x01\x80\xbb\x00\x00\x00\x00\x00';A._write_page(C,2,0);A._write_page(b'OpusTags\x04\x00\x00\x00Kodi\x00\x00\x00\x00',0,0)
	@classmethod
	def _ogg_crc(B,data):
		A=0;C=B._CRC_TABLE
		for D in data:A=A<<8&4294967295^C[(A>>24^D)&255]
		return A
	def _write_page(A,packet,header_type=0,granule=0):
		B=packet;C=[];D=len(B)
		while D>=255:C.append(255);D-=255
		C.append(D);E=bytes(C);F=struct.pack('<4sBBqIIIB',_d,0,header_type,granule,A.serial,A.seq,0,len(E));A.seq+=1;G=A._ogg_crc(F+E+B);A.out.extend(F[:22]+struct.pack('<I',G)+F[26:]+E+B)
	def add_packet(A,packet):A.granule+=960;A._write_page(packet,0,A.granule)
def _read_vint(buf,pos,mask_first_bit=_B):
	B=buf;A=pos
	if A>=len(B):return _A,A
	F=B[A]
	if F==0:return _A,A+1
	C=1;D=128
	while not F&D and C<=8:D>>=1;C+=1
	if A+C>len(B):return _A,len(B)
	E=B[A]&(~D if mask_first_bit else 255)
	for G in range(1,C):E=E<<8|B[A+G]
	return E,A+C
def _unpack_lacing(payload,lacing):
	G=lacing;A=payload
	if G==0 or len(A)<2:return[A]
	H=A[0]+1;B=1;I=[]
	if G==1:
		for Q in range(H-1):
			E=0
			while B<len(A):
				N=A[B];B+=1;E+=N
				if N<255:break
			I.append(E)
	elif G==2:O=(len(A)-1)//H;return[A[1+B*O:1+(B+1)*O]for B in range(H)]
	elif G==3:
		F=A[B];C=1;D=128
		while not F&D and C<=4:D>>=1;C+=1
		J=F&~D
		for K in range(1,C):J=J<<8|A[B+K]
		B+=C;I.append(J);P=J
		for Q in range(H-2):
			F=A[B];C=1;D=128
			while not F&D and C<=4:D>>=1;C+=1
			L=F&~D
			for K in range(1,C):L=L<<8|A[B+K]
			B+=C;R=(1<<7*C-1)-1;P+=L-R;I.append(P)
	M=[]
	for E in I:M.append(A[B:B+E]);B+=E
	M.append(A[B:]);return M
def _probe_mkv_tracks(buf):
	M='uid';H=buf;D=0;Q={408125543,374648427,174,225,307544935,29555,25536,26568,28032,20532};F=[];A={};E=_C;J=[];K='';G=''
	def L():
		if not J or not G:return
		B=K.upper()
		for A in F:
			if A.get(M)in J:
				if B=='TITLE'and not A.get(_K):A[_K]=G
				elif B=='LANGUAGE'and A.get(_H)in('',_R):A[_H]=G.lower()
	while D<len(H):
		B,D=_read_vint(H,D,_C)
		if B is _A:break
		I,D=_read_vint(H,D,_B)
		if I is _A:break
		if B==524531317:
			if A.get(_E)in(2,17):F.append(A);A={}
			if E:L()
			break
		if B in Q:
			if B==174:
				if A.get(_E)in(2,17):F.append(A)
				A={_H:_R,_K:'',_e:_I,_A1:'MKV',M:0}
			elif B==29555:
				if A.get(_E)in(2,17):F.append(A);A={}
				if E:L()
				E=_B;J=[];K='';G=''
			elif B==26568:
				if E:L()
				K='';G=''
			continue
		if I<16384 and D+I<=len(H):
			C=H[D:D+I]
			if B==215:A[_L]=int.from_bytes(C,_D)
			elif B==29637:A[M]=int.from_bytes(C,_D)
			elif B==131:A[_E]=int.from_bytes(C,_D)
			elif B==134:A[_f]=C.decode(_M,errors=_N)
			elif B==25506:A[_e]=C
			elif B==2274717:
				N=C.decode(_M,errors=_N).strip(_S).lower()
				if N:A[_H]=N.split('-')[0]
			elif B==2274716:
				O=C.decode(_M,errors=_N).strip(_S).lower()
				if O and A.get(_H)in('',_R):A[_H]=O
			elif B==21358:A[_K]=C.decode(_M,errors=_N).strip(_S)
			elif B==159:A[_A0]=int.from_bytes(C,_D)
			elif B==16980:
				P=int.from_bytes(C,_D)
				if P==0:A['comp']='zlib'
				elif P==3:A['comp']='header'
			elif B==16981:A['strip']=C
			elif B==25541 and E:J.append(int.from_bytes(C,_D))
			elif B==17827 and E:K=C.decode(_M,errors=_N).strip(_S)
			elif B==17543 and E:G=C.decode(_M,errors=_N).strip(_S)
		D+=I
	if A.get(_E)in(2,17):F.append(A)
	if E:L()
	return F
def _iter_mp4_boxes(data):
	B=data;A=0
	while A+8<=len(B):
		C=struct.unpack(_T,B[A:A+4])[0];E=B[A+4:A+8];D=8
		if C==1 and A+16<=len(B):C=struct.unpack('>Q',B[A+8:A+16])[0];D=16
		if C<D or A+C>len(B):break
		yield(E,B[A+D:A+C]);A+=C
_DL_SESSION=requests.Session()
_DL_ADAPTER=requests.adapters.HTTPAdapter(pool_connections=8,pool_maxsize=8,max_retries=2)
_DL_SESSION.mount(_U,_DL_ADAPTER)
_DL_SESSION.mount(_G,_DL_ADAPTER)
def _read_universal_bytes(url,headers,start_off,length):
	G=length;C=url;B=start_off
	if _is_aborted():return _I
	if C.lower().startswith((_U,_G)):
		H=dict(headers);H[_A2]=_AF.format(B,B+G-1);A=bytearray()
		with _DL_SESSION.get(C,headers=H,stream=_B,timeout=(10,30))as I:
			I.raise_for_status()
			for J in I.iter_content(chunk_size=65536):
				if _is_aborted():return _I
				if J:A.extend(J)
		return bytes(A)
	D=xbmcvfs.File(C,_g)
	try:
		if B>0:D.seek(B,0)
		A=bytearray();E=G
		while E>0 and not _is_aborted():
			F=D.readBytes(min(65536,E))
			if not F:break
			A.extend(F);E-=len(F)
		return bytes(A)if not _is_aborted()else _I
	finally:D.close()
def _iter_universal_chunks(url,headers,chunk_size=2097152):
	F=chunk_size;C=url
	if C.lower().startswith((_U,_G)):
		B=0;D=0
		while not _is_aborted():
			G=dict(headers)
			if B>0:G[_A2]='bytes={0}-'.format(B)
			try:
				with requests.get(C,headers=G,stream=_B,timeout=(30,180))as E:
					if B>0 and E.status_code==200:break
					E.raise_for_status()
					for A in E.iter_content(chunk_size=F):
						if _is_aborted():return
						if A:B+=len(A);D=0;yield A
					break
			except Exception:
				if _is_aborted():return
				D+=1
				if D>5 or B==0:raise
				time.sleep(1.5)
	else:
		H=xbmcvfs.File(C,_g)
		try:
			while not _is_aborted():
				A=H.readBytes(F)
				if not A:break
				yield bytes(A)
		finally:H.close()
def _probe_mp4_tracks(url,headers,file_size,first_chunk):
	Z='>{0}I';Y=b'moov';T=headers;O=file_size;F=first_chunk;H=_I;B=0
	while B+8<=len(F):
		E=struct.unpack(_T,F[B:B+4])[0];P=F[B+4:B+8];I=8
		if E==1 and B+16<=len(F):E=struct.unpack('>Q',F[B+8:B+16])[0];I=16
		if E<I:break
		if P==Y:
			if B+E<=len(F):H=F[B+I:B+E]
			else:H=bytes(_read_universal_bytes(url,T,B+I,E-I))
			break
		B+=E
	if not H and O>0:
		U=max(0,O-8388608);Q=bytes(_read_universal_bytes(url,T,U,O-U));J=Q.find(Y)
		if J>=4:E=struct.unpack(_T,Q[J-4:J])[0];H=Q[J+4:J-4+E]
	V=[];W=0
	for(P,a)in _iter_mp4_boxes(H):
		if P!=b'trak':continue
		W+=1;D={_L:W,_E:0,_H:_R,_f:'aac',_K:'',_e:_I,_A1:'MP4','stsz':[],_A3:[],'stsc':[]}
		for(b,c)in _iter_mp4_boxes(a):
			if b==b'mdia':
				for(R,G)in _iter_mp4_boxes(c):
					if R==b'mdhd'and len(G)>=24:d=G[0];S=struct.unpack('>H',G[20:22]if d==0 else G[32:34])[0];D[_H]='{0}{1}{2}'.format(chr((S>>10&31)+96),chr((S>>5&31)+96),chr((S&31)+96))
					elif R==b'hdlr'and len(G)>=12 and G[8:12]==b'soun':D[_E]=2
					elif R==b'minf':
						for(e,f)in _iter_mp4_boxes(G):
							if e==b'stbl':
								for(K,A)in _iter_mp4_boxes(f):
									if K==b'stsd'and len(A)>=16:
										L=A[8:];D[_f]=L[4:8].decode('ascii',errors=_N);M=L.find(b'esds')
										if M!=-1:
											N=L[M:].find(b'\x05')
											if N!=-1 and M+N+4<=len(L):D[_e]=L[M+N+2:M+N+4]
									elif K==b'stsz'and len(A)>=12:X,C=struct.unpack('>II',A[4:12]);D['stsz']=[X]*C if X>0 else list(struct.unpack(Z.format(C),A[12:12+C*4]))
									elif K==b'stco'and len(A)>=8:C=struct.unpack(_T,A[4:8])[0];D[_A3]=list(struct.unpack(Z.format(C),A[8:8+C*4]))
									elif K==b'co64'and len(A)>=8:C=struct.unpack(_T,A[4:8])[0];D[_A3]=list(struct.unpack('>{0}Q'.format(C),A[8:8+C*8]))
									elif K==b'stsc'and len(A)>=8:C=struct.unpack(_T,A[4:8])[0];D['stsc']=[struct.unpack('>III',A[8+B*12:20+B*12])[:2]for B in range(C)]
		if D[_E]==2:V.append(D)
	return V
def _parse_sub_block(block_raw,target_num,cluster_tc,duration_ticks,tc_scale,srt_entries,track_info=_A):
	E=track_info;D=block_raw;H=D[0];B=1;F=128
	while not H&F and B<=4:F>>=1;B+=1
	G=H&~F
	for M in range(1,B):G=G<<8|D[M]
	if G!=target_num or len(D)<=B+3:return
	N=int.from_bytes(D[B:B+2],_D,signed=_B);C=D[B+3:]
	if E:
		I=E.get('comp')
		if I=='zlib':
			for O in(15,-15,47):
				try:C=zlib.decompress(C,O);break
				except Exception:continue
		elif I=='header':C=(E.get('strip')or _I)+C
	try:A=C.decode(_M)
	except UnicodeDecodeError:A=C.decode('cp1252',errors='replace')
	A=A.strip(_S).strip()
	if not A or len(A)>600:return
	if'�'in A or any(128<=ord(A)<=159 for A in A):return
	if re.search('[\\x80-\\xff]{3,}',A):return
	P=sum(1 for A in A if ord(A)>127)
	if len(A)>=6 and P/float(len(A))>.3:return
	if re.match('^\\d+,\\d+,[^,]*,[^,]*,\\d+,\\d+,\\d+,[^,]*,',A):
		J=A.split(',',8)
		if len(J)==9:A=J[8]
	A=A.replace('&gt;','>').replace('&lt;','<').replace('\\N',_P).replace('\\n',_P).replace('\\h',' ')
	for(Q,R)in[('</?c[^>]*>',''),('\\[/?br\\]',_P),('<br\\s*/?>',_P),('\\{[^\\}]+\\}',''),('</?(i|b|u|em|strong|font|span)[^>]*>',''),('\\[/?(i|b|u|font|color)[^\\]]*\\]','')]:A=re.sub(Q,R,A,flags=re.IGNORECASE)
	A=_P.join([A.strip()for A in A.splitlines()if A.strip()])
	if not A:return
	K=tc_scale/1e9;L=(cluster_tc+N)*K;S=L+duration_ticks*K;srt_entries.append((L,S,A))
def _extract_all_blocks_in_window(win,target_num,tick_sec,track_info,found_map,ws=0,w_pts=_A):
	U=found_map;T=track_info;S=tick_sec;N=w_pts;L=target_num;D=win;V=len(D);C=memoryview(D);M=bytes([128|L])if 1<=L<=126 else _I;W=int(S*1000000000)
	def X(local_pos):
		if not N:return _J
		B=ws+local_pos;A=N[0][0]
		for(C,D)in N:
			if D<=B+4096:A=C
			else:break
		return A*S
	for Y in(b'\xa3',b'\xa0'):
		F=D.find(Y)
		while 0<=F<V-8:
			Z=D[F];I,A=_read_vint(C,F+1,_B)
			if I is not _A and 4<=I<=2048 and A+I<=V:
				if Z==163:
					if not M or D[A:A+1]==M:
						d,J=_read_vint(C,A,_B)
						if d==L and J>0 and A+J+3<A+I:
							a=D[A+J+2]
							if a&112==0:
								e=int.from_bytes(C[A+J:A+J+2],_D,signed=_B);f=bytes(C[A+J+3:A+I]);B=[];_parse_sub_block(b'\x81'+e.to_bytes(2,_D,signed=_B)+bytes([a])+f,1,0,3000,W,B,T)
								if B:K=X(F);G=max(_J,K+B[0][0]);O=max(G+1.,K+B[0][1]);U[round(G,2),B[0][2]]=G,O,B[0][2]
				elif Z==160:
					P=A;b=A+I;Q=_A;c=3000
					while P<b-4:
						R,g=_read_vint(C,P,_C)
						if R is _A:break
						H,E=_read_vint(C,g,_B)
						if H is _A or E+H>b:break
						if R==161 and 4<=H<=2048:
							if not M or D[E:E+1]==M:Q=bytes(C[E:E+H])
						elif R==155 and H<=8:c=int.from_bytes(C[E:E+H],_D)
						P=E+H
					if Q:
						B=[];_parse_sub_block(Q,L,0,c,W,B,T)
						if B:K=X(F);G=max(_J,K+B[0][0]);O=max(G+1.,K+B[0][1]);U[round(G,2),B[0][2]]=G,O,B[0][2]
			F=D.find(Y,F+1)
	del C
def _fast_cues_hybrid_extract(meta,track_info):
	A8=b'\x1cS\xbbk';x=track_info;h=meta;O=h['url']
	if not O.lower().startswith((_U,_G)):return
	S=h[_AA];L=h[_AB];y=x[_L]
	if L<=0:return
	B=_read_universal_bytes(O,S,0,min(1048576,L))
	if not B.startswith(_AG):return
	i,P,U,z=0,0,_A,1000000
	while i<len(B)-8:
		F,Q=_read_vint(B,i,_C)
		if F is _A:break
		A,C=_read_vint(B,Q,_B)
		if F==408125543:P=C;break
		if A is _A:break
		i=C+A
	if P==0:return
	j=P
	while j<len(B)-8:
		F,Q=_read_vint(B,j,_C)
		if F is _A:break
		A,C=_read_vint(B,Q,_B)
		if A is _A or F==524531317:break
		if F==357149030 and C+A<=len(B):
			J=C
			while J<C+A-4:
				A9,V=_read_vint(B,J,_C);W,G=_read_vint(B,V,_B)
				if A9==2807729 and W and W<=8:z=int.from_bytes(B[G:G+W],_D)or 1000000
				if not W:break
				J=G+W
		elif F==290298740 and C+A<=len(B):
			J=C
			while J<C+A-4:
				AA,V=_read_vint(B,J,_C);b,G=_read_vint(B,V,_B)
				if AA==19899 and b:
					R,A0,k=G,_A,_A
					while R<G+b-2:
						X,l=_read_vint(B,R,_C);E,H=_read_vint(B,l,_B)
						if X==21419 and E:A0=B[H:H+E]
						elif X==21420 and E and E<=8:k=int.from_bytes(B[H:H+E],_D)
						if not E:break
						R=H+E
					if A0==A8 and k is not _A:U=P+k
				if not b:break
				J=G+b
		j=C+A
	D,m=_A,0
	if U and U<L:
		try:
			A1=_read_universal_bytes(O,S,U,24);F,Q=_read_vint(A1,0,_C)
			if F==475249515:
				A,C=_read_vint(A1,Q,_B)
				if A and A<=8388608:D=_read_universal_bytes(O,S,U,C+A);m=C
		except Exception:D=_A
	if D is _A:
		n=min(6291456,L);Y=_read_universal_bytes(O,S,L-n,n);I=Y.rfind(A8)
		if I<0:return
		F,Q=_read_vint(Y,I,_C);A,C=_read_vint(Y,Q,_B)
		if not A or A>8388608:return
		o=C-I+A;D=Y[I:I+o]if I+o<=len(Y)else _read_universal_bytes(O,S,L-n+I,o);m=C-I
	M=[];J=m
	while J<len(D)-4:
		F,V=_read_vint(D,J,_C)
		if F is _A:break
		A,G=_read_vint(D,V,_B)
		if A is _A or G+A>len(D):break
		if F==187:
			p,R=_A,G
			while R<G+A-2:
				X,l=_read_vint(D,R,_C);E,H=_read_vint(D,l,_B)
				if not E or H+E>G+A:break
				if X==179 and E<=8:p=int.from_bytes(D[H:H+E],_D)
				elif X==183:
					q,A2,r,s=H,_A,_A,_A
					while q<H+E-2:
						t,AB=_read_vint(D,q,_C);K,N=_read_vint(D,AB,_B)
						if not K or N+K>H+E:break
						if t==247 and K<=8:A2=int.from_bytes(D[N:N+K],_D)
						elif t==241 and K<=8:r=int.from_bytes(D[N:N+K],_D)
						elif t==240 and K<=8:s=int.from_bytes(D[N:N+K],_D)
						q=N+K
					if p is not _A and A2==y and r is not _A and s is not _A:M.append((p,P+r+s))
				R=H+E
		J=G+A
	if len(M)<20:return
	M.sort(key=lambda x:x[1]);c=[];d=max(P,M[0][1]-4096);Z=min(L-1,M[0][1]+8192);T=[M[0]]
	for e in M[1:]:
		AC=max(P,e[1]-4096);u=min(L-1,e[1]+8192)
		if u-d<=4194304:Z=max(Z,u);T.append(e)
		else:c.append((d,Z,T));d,Z,T=AC,u,[e]
	c.append((d,Z,T));AD=z/1e9;v={};A3=len(c)
	for(A4,(w,AE,T))in enumerate(c):
		if _is_aborted():return
		try:
			A5=_read_universal_bytes(O,S,w,AE-w+1)
			if A5:_extract_all_blocks_in_window(A5,y,AD,x,v,ws=w,w_pts=T)
		except Exception:0
		A6=15+int((A4+1)/float(A3)*80);yield'PROG_AI:{0}:Extragere text: {1}% ({2}/{3})\n'.format(min(95,A6),min(95,A6),A4+1,A3)
	if len(v)>=int(len(M)*.7):
		f=sorted(v.values(),key=lambda x:x[0]);A7=[]
		for(I,(g,a,AF))in enumerate(f,start=1):
			if I<len(f)and a>f[I][0]>g:a=f[I][0]
			if a<=g:a=g+1.5
			A7.append(_A9.format(I,format_srt_time(g),format_srt_time(a),AF))
		yield(_A4,_Q.join(A7)+_Q)
def _pure_extract_generator(meta,track_info,out_file=_A):
	X=meta;K=out_file;J=track_info;Y=X['url'];m=X[_AA];F=X[_AB];A9=X[_A1];Z=J[_L];AK=J.get(_E,2);y=J.get(_f,'').upper();z=J.get(_e,_I)
	if AK==17:
		if A9=='MKV'and F>209715200:
			for A0 in _fast_cues_hybrid_extract(X,J):
				yield A0
				if isinstance(A0,tuple)and A0[0]==_A4:return
		M=bytearray();Q=0;a=5;A1=0;A2=1000000;R=[];A3={408125543,374648427,174,524531317,160,357149030};n=_C;b=_A
		for c in _iter_universal_chunks(Y,m,chunk_size=1048576):
			if _is_aborted():return
			M.extend(c);Q+=len(c);G=0;d=len(M);B=memoryview(M)
			while G<d-16:
				H,A4=_read_vint(B,G,_C)
				if H is _A:break
				C,A=_read_vint(B,A4,_B)
				if C is _A:break
				if H in A3:
					if H==160:n=_B;b=_A
					G=A;continue
				if A+C>d:break
				if H==2807729 and C<=8:A2=int.from_bytes(B[A:A+C],_D)
				elif H==231 and C<=8:A1=int.from_bytes(B[A:A+C],_D)
				elif H in(161,163)and C>4:
					e=B[A];N=1;S=128
					while not e&S and N<=4:S>>=1;N+=1
					T=e&~S
					for U in range(1,N):T=T<<8|B[A+U]
					if T==Z:
						AA=bytes(B[A:A+C])
						if H==161 and n:b=AA
						else:_parse_sub_block(AA,Z,A1,3000,A2,R,J)
				elif H==155 and n and C<=8:
					if b is not _A:AL=int.from_bytes(B[A:A+C],_D);_parse_sub_block(b,Z,A1,AL,A2,R,J);b=_A;n=_C
				G=A+C
			del B
			if G>0:del M[:G]
			if F>0:
				E=15+int(Q/F*75)
				if E>=a+2:a=E;f=Q/1048576;g=F/1048576;yield'PROG_AI:{0}:Extragere text: {1}% ({2:.0f}/{3:.0f} MB)\n'.format(min(95,E),min(95,E),f,g)
		R.sort(key=lambda x:x[0]);AB=[]
		for(V,(o,h,AM))in enumerate(R,start=1):
			if V<len(R)and h>R[V][0]>o:h=R[V][0]
			if h<=o:h=o+1.5
			AB.append(_A9.format(V,format_srt_time(o),format_srt_time(h),AM))
		yield(_A4,_Q.join(AB)+_Q);return
	if A9=='MP4':
		A5,AC,AN=J['stsz'],J[_A3],J['stsc'];p=[];q=0
		for AD in range(len(AC)):
			AE=1
			for(AO,AP)in AN:
				if AD+1>=AO:AE=AP
				else:break
			O=AC[AD]
			for _ in range(AE):
				if q>=len(A5):break
				p.append((O,A5[q]));O+=A5[q];q+=1
		r=[]
		if p:
			W,AF=p[0];s=W+AF;t=[(W,AF)]
			for(O,i)in p[1:]:
				if O+i-W<6291456:s=O+i;t.append((O,i))
				else:r.append((W,s,t));W,s,t=O,O+i,[(O,i)]
			r.append((W,s,t))
		j='MP4A'in y;u=_parse_aac_config(z);I=0
		def AQ(grp):
			if _is_aborted():return bytearray()
			A,E,F=grp;G=_read_universal_bytes(Y,m,A,E-A);B=bytearray()
			for(C,H)in F:
				D=G[C-A:C-A+H]
				if j:B.extend(_make_adts_header(len(D),*u))
				B.extend(D)
			return B
		from concurrent.futures import ThreadPoolExecutor as A6;k=A6(max_workers=4)
		try:
			v=[k.submit(AQ,A)for A in r]
			for(V,AG)in enumerate(v):
				if _is_aborted():return
				while not AG.done():
					if _is_aborted():return
					xbmc.sleep(100)
				D=AG.result()
				if K is not _A and D:K.write(D)
				I+=len(D);E=10+int((V+1)/max(1,len(r))*75);yield'PROG_AI:{0}:Extragere sunet MP4: {1}% (Audio: {2:.1f} MB)\n'.format(E,E,I/1048576)
		finally:cancel_extraction();k.shutdown(wait=_C)
		yield(_A5,I);return
	j='AAC'in y;l='OPUS'in y;u=_parse_aac_config(z);L=_SimpleOggOpusMuxer(z)if l else _A;I=0
	if Y.lower().startswith((_U,_G))and F>20971520:
		w=4;AH=F//w;AI=[]
		for U in range(w):AR=U*AH;AS=F-1 if U==w-1 else min(F-1,(U+1)*AH+1048576);AI.append((AR,AS))
		A7=threading.Lock();x=[0,0]
		def AT(slice_args):
			M,V=slice_args
			if _is_aborted():return[]
			N=dict(m);N[_A2]=_AF.format(M,V);W=b'\x1fC\xb6u';B=bytearray();F=_C;O=0;G=M;P=[]
			with _DL_SESSION.get(Y,headers=N,stream=_B,timeout=(10,30))as Q:
				Q.raise_for_status()
				for H in Q.iter_content(chunk_size=65536):
					if _is_aborted():return[]
					if not H:continue
					with A7:x[0]+=len(H)
					B.extend(H);A=0;I=len(B)
					while A<I-16:
						X=G+A
						if not F:
							J=B.find(W,A)
							if J==-1:A=max(0,I-3);break
							A=J+4;R,A=_read_vint(B,A,_B)
							if R is _A:A=J;break
							F=_B;O=G+A+R;continue
						if X>=O:F=_C;continue
						S,a=_read_vint(B,A,_C)
						if S is _A:break
						D,C=_read_vint(B,a,_B)
						if D is _A or C+D>I:break
						if S in(163,161)and D>4:
							T=B[C];E=1;K=128
							while not T&K and E<=4:K>>=1;E+=1
							L=T&~K
							for b in range(1,E):L=L<<8|B[C+b]
							if L==Z:
								c=B[C+E+2];d=c>>1&3;e=bytes(B[C+E+3:C+D]);U=_unpack_lacing(e,d);P.extend(U);f=sum(len(A)+(7 if j else 0)for A in U)
								with A7:x[1]+=f
						A=C+D
					if A>0:del B[:A];G+=A
			return P
		from concurrent.futures import ThreadPoolExecutor as A6;k=A6(max_workers=w)
		try:
			v=[k.submit(AT,A)for A in AI];g=F/1048576
			while not all(A.done()for A in v):
				if _is_aborted():return
				xbmc.sleep(200)
				with A7:AJ,AU=x[0],x[1]
				E=10+int(min(1.,AJ/float(F))*75);f=AJ/1048576;A8=AU/1048576;yield'PROG_AI:{0}:Extragere MKV: {1}% ({2:.0f}/{3:.0f} MB | Audio: {4:.1f} MB)\n'.format(min(85,E),min(85,E),f,g,A8)
			for AV in v:
				if _is_aborted():return
				AW=AV.result();D=bytearray()
				for P in AW:
					if l:L.add_packet(P)
					elif j:D.extend(_make_adts_header(len(P),*u));D.extend(P)
					else:D.extend(P)
				if l and L.out:
					if K is not _A:K.write(L.out)
					I+=len(L.out);L.out.clear()
				elif D:
					if K is not _A:K.write(D)
					I+=len(D)
		finally:cancel_extraction();k.shutdown(wait=_C)
		yield(_A5,I);return
	M=bytearray();Q=0;a=5;A3={408125543,374648427,174,524531317,160}
	for c in _iter_universal_chunks(Y,m,chunk_size=65536):
		if _is_aborted():return
		M.extend(c);Q+=len(c);G=0;d=len(M);D=bytearray();B=memoryview(M)
		while G<d-16:
			H,A4=_read_vint(B,G,_C)
			if H is _A:break
			C,A=_read_vint(B,A4,_B)
			if C is _A:break
			if H in A3:G=A;continue
			if A+C>d:break
			if H in(163,161)and C>4:
				e=B[A];N=1;S=128
				while not e&S and N<=4:S>>=1;N+=1
				T=e&~S
				for U in range(1,N):T=T<<8|B[A+U]
				if T==Z:
					AX=B[A+N+2];AY=AX>>1&3;AZ=bytes(B[A+N+3:A+C])
					for P in _unpack_lacing(AZ,AY):
						if l:L.add_packet(P)
						elif j:D.extend(_make_adts_header(len(P),*u));D.extend(P)
						else:D.extend(P)
			G=A+C
		del B
		if G>0:del M[:G]
		if l and L.out:
			if K is not _A:K.write(L.out)
			I+=len(L.out);L.out.clear()
		elif D:
			if K is not _A:K.write(D)
			I+=len(D)
		if F>0:
			E=10+int(Q/F*75)
			if E>=a+4:a=E;f=Q/1048576;g=F/1048576;A8=I/1048576;yield'PROG_AI:{0}:Extragere: {1}% ({2:.0f}/{3:.0f} MB | Audio: {4:.1f} MB)\n'.format(min(85,E),min(85,E),f,g,A8)
	yield(_A5,I)
def _detect_language_5_anchors(temp_path,dg_key):
	O=temp_path
	try:
		G=os.path.getsize(O)
		if G<409600:return''
		E=min(358400,G//8);U=[.15,.35,.5,.7,.85];C=[]
		with open(O,_g)as F:
			V=F.read(4);P=V.startswith(_d);I=_I
			if P:
				F.seek(0);J=F.read(4096);Q=J.find(_d,4);R=J.find(_d,Q+4)if Q!=-1 else-1
				if R!=-1:I=J[:R]
			for W in U:
				K=int(G*W);K=max(0,min(G-E-4096,K));F.seek(K);B=F.read(E+4096)
				if not B:continue
				if P and I:
					A=B.find(_d)
					if A!=-1:C.append(I+B[A:A+E])
				else:
					A=B.find(b'\xff\xf1')
					if A==-1:A=B.find(b'\xff\xf9')
					if A!=-1 and A<4096:C.append(B[A:A+E])
					else:C.append(B[:E])
		if not C:return''
		X='api.'+_A6;Y=_G+X+'/v1/listen?model=nova-2&detect_language=true';Z={_A7:_A8+dg_key,_AH:_AI};D={};S=0
		for(a,b)in enumerate(C):
			if _is_aborted():return''
			try:
				L=requests.post(Y,headers=Z,data=b,timeout=15)
				if L.status_code==429:xbmc.sleep(1500);break
				if L.status_code==200:
					c=L.json();M=c.get('results',{}).get(_A0,[{}])[0];T=(M.get('detected_language')or'').lower().strip();N=float(M.get('language_confidence')or _J);d=M.get(_AE,[{}])[0].get('words',[])
					if T and len(d)>=3:
						H=T.split('-')[0]
						if H==_V and N<.8:continue
						if H==_F and N>=.4:return _F
						D[H]=D.get(H,_J)+(1.+N);S+=1
						if S>=3 and len(D)==1:break
			except Exception:0
			if a<len(C)-1:xbmc.sleep(200)
		if not D:return''
		if _F in D:return _F
		return max(D.items(),key=lambda x:x[1])[0]
	except Exception as e:xbmc.log('Anchor language detect error: '+repr(e),xbmc.LOGWARNING);return''
def probe_video(video_url):
	c='title';b='language';a='tags';Z='codec_name';Y='message';Q=video_url;P='ok';O='/'
	try:
		B,I=_parse_kodi_url(Q)
		if B.lower().startswith((_U,_G)):R=dict(I);R[_A2]='bytes=0-1048575';E=requests.get(B,headers=R,timeout=20,allow_redirects=_B);E.raise_for_status();B=E.url;J=E.headers.get('Content-Range','');K=int(J.split(O)[-1])if O in J and J.split(O)[-1].isdigit()else 0;D=E.content
		else:
			L=xbmcvfs.File(B,_g)
			try:K=L.size();D=bytes(L.readBytes(1048576))
			finally:L.close()
		if D.startswith(_AG):S='MKV';T=_probe_mkv_tracks(D)
		elif b'ftyp'in D[:32]:S='MP4';T=_probe_mp4_tracks(B,I,K,D)
		else:return{P:_C,Y:'Format necunoscut (nu este MKV sau MP4)'}
		F=[];d=bool(get_deepgram_key());U={};e=re.compile('\\b(descriptive|audio\\s*description|visually\\s*impaired|visual\\s*impaired|commentary|isolated\\s*score|director)\\b',re.IGNORECASE);f='pgs','vobsub','dvd_subtitle','dvb_subtitle','xsub'
		for A in T:
			M=A[_L];G=A.get(_f,'unknown');N=G.lower();V=A.get(_H)or _R;H=A.get(_K,'');U[str(M)]=A
			if A.get(_E)==17:
				if any(A in N for A in f):continue
				F.append({_L:M,Z:G,a:{b:V,c:H}})
			elif A.get(_E)==2 and d:
				if H and e.search(H):continue
				C=A.get(_A0,2);W='7.1'if C>=8 else'5.1'if C==6 else'2.0'if C==2 else'{0}ch'.format(C);g='opus'in N and C>=6 or'flac'in N or C>=8;h='AUDIO AI [GREU {0}]'.format(W)if g else'AUDIO AI [{0}]'.format(W);F.append({_L:M,Z:'audio-'+G,a:{b:V,c:'{0} ({1})'.format(h,H or G)}})
		PURE_PROBE_CACHE[Q]={'url':B,_AA:I,_AB:K,_A1:S,_AC:U};return{P:_B,'found':bool(F),'all_tracks':F}
	except Exception as X:xbmc.log('Pure probe error: '+repr(X),xbmc.LOGERROR);return{P:_C,Y:str(X)}
def extract_subtitle(v_url,t_idx='0'):
	C=v_url;reset_cancel()
	try:
		A=PURE_PROBE_CACHE.get(C)
		if not A:probe_video(C);A=PURE_PROBE_CACHE.get(C)
		E=A[_AC][str(t_idx)];yield'PROG_AI:10:Pornire extragere subtitrare text...\n';D=''
		for B in _pure_extract_generator(A,E):
			if isinstance(B,tuple)and B[0]==_A4:D=B[1]
			else:yield B
		if D.strip():yield _AJ;yield D
	except Exception as F:xbmc.log('Pure extract text error: '+repr(F),xbmc.LOGERROR)
def _alege_limba_manual_dialog(titlu='Ancorele nu au găsit limba - Alege tu:'):
	A=[('Multi-limbă (EN / ES / FR / DE / IT)',_AD),(_AK,_F),(_AL,_V),(_AM,'sq'),(_AN,_h),(_AO,_j),(_AP,_W),(_AQ,_X),(_AR,_k),(_AS,_l),(_AT,_m),(_AU,_n),(_AV,_o),(_AW,_Y),(_AX,_Z),(_AY,_a),(_AZ,_p),(_Aa,_q),(_Ab,_s),(_Ac,_t),(_Ad,_u),(_Ae,_O),(_Af,_b),(_Ag,_v),(_Ah,_w),(_Ai,_x),(_Aj,_y),(_Ak,_c),(_Al,_z),(_Am,'sv'),(_An,'tr'),(_Ao,'uk'),(_Ap,'vi')];B=xbmcgui.Dialog().select(titlu,[A[0]for A in A])
	if B==-1:return''
	return A[B][1]
def extract_audio_ai(v_url,t_idx='0'):
	b='AUTO';S='res';R='auto';M='err';L='ms';H=v_url;reset_cancel();B=''
	try:
		I=get_deepgram_key()
		if not I:yield'PROG_AI:0:Eroare! Lipseste cheia Deepgram in setari!\n';xbmc.sleep(2000);return
		yield'PROG_AI:1:Verificare cheie si credit Deepgram...\n';T=get_deepgram_balance_text(I)
		if'invalidă'in T:yield'PROG_AI:0:EROARE: Cheia Deepgram este invalida!\n';xbmc.sleep(3000);return
		yield'PROG_CREDIT:{0}\n'.format(T);J=PURE_PROBE_CACHE.get(H)
		if not J:probe_video(H);J=PURE_PROBE_CACHE.get(H)
		N=J[_AC][str(t_idx)];O=xbmcvfs.translatePath(xbmcaddon.Addon().getAddonInfo('profile'))
		if not xbmcvfs.exists(O):xbmcvfs.mkdirs(O)
		B=os.path.join(O,'kodi_audio_ai_temp.bin')
		if os.path.exists(B):
			try:os.remove(B)
			except Exception:0
		yield'PROG_AI:5:Pornire extragere sunet...\n';D=0
		with open(B,'wb')as c:
			for K in _pure_extract_generator(J,N,out_file=c):
				if isinstance(K,tuple)and K[0]==_A5:D=K[1]
				else:yield K
		if D<1000 or not os.path.exists(B):return
		F=D/1048576
		if F>1950:yield'PROG_AI:0:Eroare! Sunetul ({0:.0f} MB) depaseste limita de 2 GB.\n'.format(F);xbmc.sleep(3500);return
		d=(N.get(_H)or _R).lower().strip();e={'rum':_F,'ron':_F,_F:_F,'eng':_V,_V:_V,'spa':_z,_z:_z,'fre':_Y,'fra':_Y,_Y:_Y,'ger':_Z,'deu':_Z,_Z:_Z,'ita':_s,_s:_s,'por':_w,_w:_w,'rus':_x,_x:_x,'tur':'tr','tr':'tr','hun':_u,_u:_u,'pol':_v,_v:_v,'dut':_b,'nld':_b,_b:_b,'cze':_W,'ces':_W,_W:_W,'slo':_c,'slk':_c,_c:_c,'bul':_j,_j:_j,'hrv':_l,_l:_l,'srp':_y,_y:_y,'ukr':'uk','uk':'uk','gre':_a,'ell':_a,_a:_a,'dan':_m,_m:_m,'swe':'sv','sv':'sv','nor':_O,'nob':_O,'nno':_O,_O:_O,'fin':_o,_o:_o,'jpn':_t,_t:_t,'kor':_k,_k:_k,'chi':_X,'zho':_X,'zh':_X,'hin':_p,_p:_p,'ind':_q,_q:_q,'may':L,'msa':L,L:L,'vie':'vi','vi':'vi','ara':_h,_h:_h,'heb':_n,_n:_n};A=e.get(d,'');E='FISIER'
		if not A:
			f=(H+' '+(N.get(_K)or'')).lower()
			if re.search('(\\.ro\\.|romanian|romana|dublat\\.ro|voyo)',f):A=_F;E='NUME'
		if not A:
			yield'PROG_AI:86:Detectare limba film (5 ancore)...\n';A=_detect_language_5_anchors(B,I);xbmc.sleep(300)
			if A:E='ANCORE'
			else:
				import xbmcgui as g;U=[('Detectare automată (posibil să rateze replici)',R),('Multi-limbă (EN / ES / FR / DE / IT / PT / NL / RU / JA / HI)',_AD),(_AK,_F),(_AL,_V),(_AM,'sq'),(_AN,_h),(_AO,_j),(_AP,_W),(_AQ,_X),(_AR,_k),(_AS,_l),(_AT,_m),(_AU,_n),(_AV,_o),(_AW,_Y),(_AX,_Z),(_AY,_a),(_AZ,_p),(_Aa,_q),(_Ab,_s),(_Ac,_t),(_Ad,_u),(_Ae,_O),(_Af,_b),(_Ag,_v),(_Ah,_w),(_Ai,_x),(_Aj,_y),(_Ak,_c),(_Al,_z),(_Am,'sv'),(_An,'tr'),(_Ao,'uk'),(_Ap,'vi')];V=g.Dialog().select('Ancorele nu au găsit limba - Alege limba vorbită:',[A[0]for A in U])
				if V==-1:return
				A=U[V][1]
				if A==R:E=b
				elif A==_AD:E='MULTI'
				else:E='MANUAL'
		if A=='zh':A=_X
		h='api.'+_A6
		if A==R:W='model=nova-3&detect_language=true'
		else:W='model=nova-3&language='+A
		yield'PROG_AI:88:Trimitere sunet [{0} - {1}]: 0.0 / {2:.1f} MB...\n'.format(A.upper(),E,F);i=_G+h+'/v1/listen?'+W+'&smart_format=true&punctuate=true&utterances=true&utt_split=0.8&filler_words=true';j={_A7:_A8+I,_AH:_AI,'Content-Length':str(D)}
		class k:
			def __init__(A,f_obj,total_sz):A.f=f_obj;A.total=total_sz;A.sent=0
			def __len__(A):return A.total
			def read(C,size=-1):
				A=size
				if _is_aborted():raise RuntimeError('Anulat de utilizator')
				D=1048576 if A is _A or A<=0 or A<1048576 else A;B=C.f.read(D)
				if B:C.sent+=len(B)
				return B
		G={S:_A,M:_A}
		with open(B,_g)as l:
			P=k(l,D);m=max(180,int(120+F*1.5))
			def n():
				try:G[S]=requests.post(i,headers=j,data=P,timeout=(m,300))
				except Exception as A:G[M]=A
			Q=threading.Thread(target=n,daemon=_B);Q.start()
			while Q.is_alive():
				if _is_aborted():return
				Q.join(timeout=.3);o=P.sent/1048576;p=88+int(P.sent/max(1,D)*9);yield'PROG_AI:{0}:Trimitere sunet [{1}]: {2:.1f} / {3:.1f} MB\n'.format(min(97,p),(A or b).upper(),o,F)
		if G[M]is not _A:raise G[M]
		C=G[S]
		if C is not _A and C.status_code==200:
			yield'PROG_AI:98:Generare fisier SRT...\n';X=build_clean_srt_from_words(C.json(),max_chars_per_line=42,max_lines=2)
			if X.strip():yield _AJ;yield X
			else:yield'PROG_AI:0:Nu s-a detectat vorbire in aceasta pista audio!\n';xbmc.sleep(3500)
		else:Y=C.status_code if C is not _A else'N/A';Z=C.text if C is not _A else'Fara raspuns';xbmc.log('Deepgram error ({0}): {1}'.format(Y,Z),xbmc.LOGERROR);yield'PROG_AI:0:Eroare Deepgram ({0}): {1}\n'.format(Y,Z[:55]);xbmc.sleep(5000)
	except Exception as q:a=repr(q);xbmc.log('Extract audio AI error: '+a,xbmc.LOGERROR);yield'PROG_AI:0:EROARE: {0}\n'.format(a[:75]);xbmc.sleep(5000)
	finally:
		cancel_extraction()
		if B and os.path.exists(B):
			try:os.remove(B)
			except Exception:0