.intel_syntax noprefix
.section .text
.global start, entry, export_directory, import_directory, iat_start, iat_end, data_start, code_end, end
start:
entry:
 sub rsp, 56
 cmp edx, 1
 jne attach_done
 mov [rip+module_handle], rcx
 call [rip+imp_DisableThreadLibraryCalls]
 xor ecx, ecx
 xor edx, edx
 lea r8, [rip+worker]
 xor r9d, r9d
 mov qword ptr [rsp+32], 0
 mov qword ptr [rsp+40], 0
 call [rip+imp_CreateThread]
 test rax, rax
 jz attach_done
 mov rcx, rax
 call [rip+imp_CloseHandle]
attach_done:
 mov eax, 1
 add rsp, 56
 ret
init_real:
 sub rsp,40
 lea rcx,[rip+system_name]
 xor edx,edx
 mov r8d,0x800
 call [rip+imp_LoadLibraryExW]
 mov [rip+real_module],rax
 test rax,rax
 setne al
 movzx eax,al
 add rsp,40
 ret
.macro proxy fname
.global \fname
\fname:
 sub rsp,72
 mov [rsp+32],rcx
 mov [rsp+40],rdx
 mov [rsp+48],r8
 mov [rsp+56],r9
 lea rcx,[rip+once]
 lea rdx,[rip+init_real]
 xor r8d,r8d
 xor r9d,r9d
 call [rip+imp_InitOnceExecuteOnce]
 test eax,eax
 jz failed_\fname
 mov rcx,[rip+real_module]
 lea rdx,[rip+name_\fname]
 call [rip+imp_GetProcAddress]
 test rax,rax
 jz failed_\fname
 mov rcx,[rsp+32]
 mov rdx,[rsp+40]
 mov r8,[rsp+48]
 mov r9,[rsp+56]
 add rsp,72
 jmp rax
failed_\fname:
 mov eax,0x80004005
 add rsp,72
 ret
.endm
proxy DirectInput8Create
proxy DllCanUnloadNow
proxy DllGetClassObject
proxy DllRegisterServer
proxy DllUnregisterServer
worker:
 push r12
 push r13
 sub rsp,40
 mov rcx,[rip+module_handle]
 lea rdx,[rip+path_buffer]
 mov r8d,32768
 call [rip+imp_GetModuleFileNameW]
 test eax,eax
 jz worker_done
 cmp eax,32768
 jae worker_done
 lea r12,[rip+path_buffer]
 lea r13,[r12+rax*2]
find_slash:
 cmp r13,r12
 jbe worker_done
 sub r13,2
 cmp word ptr [r13],92
 jne find_slash
 add r13,2
 lea rcx,[rip+menu_path]
 mov rdx,r13
 call copy_path
 mov rcx,r12
 xor edx,edx
 mov r8d,0x1100
 call [rip+imp_LoadLibraryExW]
 test rax,rax
 jnz menu_ready
 lea rcx,[rip+menu_error]
 call [rip+imp_OutputDebugStringW]
menu_ready:
 mov ecx,250
 call [rip+imp_Sleep]
 lea rcx,[rip+hook_path]
 mov rdx,r13
 call copy_path
 mov rcx,r12
 xor edx,edx
 mov r8d,0x1100
 call [rip+imp_LoadLibraryExW]
 test rax,rax
 jnz worker_done
 lea rcx,[rip+hook_error]
 call [rip+imp_OutputDebugStringW]
worker_done:
 xor eax,eax
 add rsp,40
 pop r13
 pop r12
 ret
copy_path:
 mov ax,[rcx]
 mov [rdx],ax
 add rcx,2
 add rdx,2
 test ax,ax
 jnz copy_path
 ret
code_end:
.balign 4096
# Import descriptors, exports and writable IAT live in this section.
data_start:
import_directory:
 .long lookup_table-start+0x1000,0,0,kernel_name-start+0x1000,iat_start-start+0x1000
 .long 0,0,0,0,0
lookup_table:
