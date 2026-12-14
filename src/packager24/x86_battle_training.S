.intel_syntax noprefix
.section .text
.global entry
entry:
 call base_update
 pushfd
 pushad
 sub esp, 12
 mov dword ptr [esp], 0
 call frame_count
 test eax, 15
 jne done
 mov eax, 295
 mov ebx, -100
 call pc
pc:
 pop ecx
 .byte 0x81, 0xc1
 .long path-pc
 xor edx, edx
 xor esi, esi
 int 0x80
 test eax, eax
 js done
 mov edi, eax
 mov ebx, eax
 mov ecx, esp
 mov edx, 7
 mov eax, 3
 int 0x80
 mov ebp, eax
 mov ebx, edi
 mov eax, 6
 int 0x80
 mov eax, 301
 mov ebx, -100
 call pc2
pc2:
 pop ecx
 .byte 0x81, 0xc1
 .long path-pc2
 xor edx, edx
 int 0x80
 test eax, eax
 jne done
 cmp ebp, 6
 jne done
 cmp dword ptr [esp], 0x39393031
 jne done
 cmp word ptr [esp+4], 0x0a38
 jne done
 mov dword ptr [esp], 0
 mov dword ptr [esp+4], 0x2af6
 mov dword ptr [esp+8], 0
 call navigate
done:
 add esp, 12
 popad
 popfd
 jmp resume
path:
.asciz "/data/data/com.miHoYo.bh3oversea/files/gm-mailbox/battle-open"


