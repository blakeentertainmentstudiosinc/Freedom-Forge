"""Build the minimal x64 dinput8 proxy with GNU as, objcopy and nm; no downloaded compiler."""
from pathlib import Path
import subprocess,struct,tempfile
ROOT=Path(__file__).resolve().parent
apis=['DisableThreadLibraryCalls','CreateThread','CloseHandle','LoadLibraryExW','InitOnceExecuteOnce','GetProcAddress','GetModuleFileNameW','OutputDebugStringW','Sleep']
exports=['DirectInput8Create','DllCanUnloadNow','DllGetClassObject','DllRegisterServer','DllUnregisterServer']
s= (ROOT/'loader.s').read_text()
for api in apis:s+=f' .quad hint_{api}-start+0x1000\n'
s+=' .quad 0\niat_start:\n'
for api in apis:s+=f'imp_{api}: .quad hint_{api}-start+0x1000\n'
s+=' .quad 0\niat_end:\n'
for api in apis:s+=f'hint_{api}: .short 0\n .asciz "{api}"\n .balign 2\n'
s+='kernel_name: .asciz "KERNEL32.dll"\n .balign 8\n'
s+='export_directory:\n .long 0,0\n .short 0,0\n .long dll_name-start+0x1000,1,5,5,export_addresses-start+0x1000,export_names-start+0x1000,export_ordinals-start+0x1000\nexport_addresses:\n'
for n in exports:s+=f' .long {n}-start+0x1000\n'
s+='export_names:\n'
for n in exports:s+=f' .long name_{n}-start+0x1000\n'
s+='export_ordinals: .short 0,1,2,3,4\ndll_name: .asciz "dinput8.dll"\n'
for n in exports:s+=f'name_{n}: .asciz "{n}"\n'
for label,value in [('system_name','dinput8.dll'),('menu_path','plugins\\mod_menu.dlp'),('hook_path','plugins\\cakehook.dlp'),('menu_error','Freedom Forge: mod_menu.dlp failed to load; check Visual C++ x64 runtime.'),('hook_error','Freedom Forge: cakehook.dlp failed to load; check Visual C++ x64 runtime.')]:
 s+=label+':\n .byte '+','.join(str(b) for b in (value+'\0').encode('utf-16le'))+'\n'
s+=' .balign 4\nrelocation_directory: .long 0x1000,12\n .short 0,0\n'
s+=' .balign 8\nonce: .quad 0\nreal_module: .quad 0\nmodule_handle: .quad 0\npath_buffer: .zero 65536\nend:\n'
with tempfile.TemporaryDirectory() as t:
 t=Path(t);(t/'loader.s').write_text(s)
 subprocess.run(['as','--64','-o',str(t/'loader.o'),str(t/'loader.s')],check=True)
 subprocess.run(['objcopy','-O','binary','-j','.text',str(t/'loader.o'),str(t/'loader.bin')],check=True)
 names={line.split()[2]:int(line.split()[0],16) for line in subprocess.check_output(['nm','-n',str(t/'loader.o')],text=True).splitlines() if len(line.split())==3}
 raw=(t/'loader.bin').read_bytes()
 if subprocess.check_output(['objdump','-r',str(t/'loader.o')],text=True).count('R_X86_64'):raise RuntimeError('Unresolved machine-code relocation')
 align=lambda n,a:(n+a-1)//a*a
 code_size=names['data_start'];data_size=len(raw)-code_size
 dos=bytearray(128);dos[:2]=b'MZ';struct.pack_into('<I',dos,60,128)
 coff=struct.pack('<HHIIIHH',0x8664,2,0,0,0,240,0x2022)
 opt=bytearray(240);struct.pack_into('<HBBIIIIIQ',opt,0,0x20b,1,0,code_size,align(data_size,512),0,0x1000+names['entry'],0x1000,0x180000000)
 struct.pack_into('<II',opt,32,4096,512);struct.pack_into('<HHHHHH',opt,40,6,0,0,0,6,0)
 struct.pack_into('<IIIIHH',opt,52,0,align(0x1000+len(raw),4096),512,0,2,0x140)
 struct.pack_into('<QQQQII',opt,72,1048576,4096,1048576,4096,0,16)
 for i,label,size in [(0,'export_directory',40),(1,'import_directory',40),(5,'relocation_directory',12),(12,'iat_start',names['iat_end']-names['iat_start'])]:struct.pack_into('<II',opt,112+i*8,0x1000+names[label],size)
 def section(name,vs,va,rs,rp,flags):return struct.pack('<8sIIIIIIHHI',name,vs,va,rs,rp,0,0,0,0,flags)
 header=bytes(dos)+b'PE\0\0'+coff+opt+section(b'.text',code_size,0x1000,code_size,512,0x60000020)+section(b'.data',data_size,0x1000+code_size,align(data_size,512),512+code_size,0xc0000040)
 out=ROOT.parent.parent/'resources/mod_loader/dinput8.dll'
 out.write_bytes(header.ljust(512,b'\0')+raw[:code_size]+raw[code_size:].ljust(align(data_size,512),b'\0'))
 import json
 (ROOT/'loader_symbols.json').write_text(json.dumps(names,indent=2))
 print('Built',out,len(out.read_bytes()))
