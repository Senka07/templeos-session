#!/usr/bin/env python3
"""Tela de boot: o texto que o kernel do original escreve antes da area de trabalho.

Kernel/KMain.HC, depois do LBts(&sys_run_level,RLf_RAW), escreve direto na
tela com RawPutChar (Kernel/Display.HC): branco sobre preto, fonte 8x8, sem
cor nem comandos DolDoc (os $FG$ do DrvRep somem), tab ate a proxima coluna
multipla de 8. A ordem e a dele:

    TempleOS V5.030   <data e hora em que o kernel foi compilado>
    Enable IRQ's
    DskChg(':');
    Defined Drives:   (DrvRep, Kernel/BlkDev/DskDrv.HC)
    MultiCore Start
    Loading Compiler

e entao o StartOS.HC compila o resto calado ate a area de trabalho aparecer.
Aqui os dados sao os do Linux: a data de compilacao do kernel que esta
rodando e os discos montados, com letras como no prompt (C: e a raiz).

A janela fica por cima de tudo ate o fundo.py aparecer (e um tempo minimo,
para dar para ler), no maximo MAXIMO_S. Um clique fecha antes.
TEMPLEOS_BOOT=0 no sessao.conf desliga.
"""
import datetime, email.utils, json, os, subprocess, sys, time

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, GLib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from texto import C, BLACK, WHITE, escreve, para_glifos
import x11

VERSAO = 5.030      # sys_os_version, Kernel/KGlbls.HC
MINIMO_S = 2.2      # para dar tempo de ler; o original leva mais ou menos isso numa VM
MAXIMO_S = 12

# DefineLstLoad("ST_DRV_TYPES", ...) em Kernel/KDefine.HC; o que o original nao
# conhece sai com o nome do Linux em maiusculas, como os dele
FS = {'vfat': 'FAT32', 'ntfs': 'NTFS', 'ntfs3': 'NTFS', 'iso9660': 'ISO9660'}
# ST_BLKDEV_TYPES
TRANSPORTE = {'sata': 'ATA', 'ata': 'ATA', 'pata': 'ATA', 'nvme': 'NVME', 'usb': 'USB',
              'scsi': 'ATA', 'mmc': 'MMC', 'virtio': 'VIRTIO'}

def data_kernel():
    """sys_compile_time: aqui, quando o kernel Linux rodando foi compilado."""
    try:
        v = open('/proc/sys/kernel/version').read()
        # "#1 SMP PREEMPT_DYNAMIC Tue, 24 Nov 2026 04:08:01 +0000"
        partes = v.split()
        for i in range(len(partes)):
            try:
                return email.utils.parsedate_to_datetime(' '.join(partes[i:])).astimezone()
            except (TypeError, ValueError, IndexError):
                continue
    except OSError:
        pass
    return datetime.datetime.now()

def setor(nome, arquivo):
    try:
        return int(open('/sys/class/block/%s/%s' % (nome, arquivo)).read()) * 512
    except (OSError, ValueError):
        return None

def discos():
    """Sistemas de arquivos montados, a raiz primeiro (e a letra C, o ':' do boot)."""
    try:
        r = subprocess.run(['lsblk', '-J', '-o',
                            'NAME,FSTYPE,MODEL,TRAN,MAJ:MIN,TYPE,MOUNTPOINTS,PKNAME,PARTN'],
                           capture_output=True, text=True, timeout=3)
        arvore = json.loads(r.stdout)['blockdevices']
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return []
    lista = []

    def anda(nos, pai):
        for n in nos:
            n['_pai'] = pai
            pontos = [p for p in (n.get('mountpoints') or []) if p and p != '[SWAP]']
            if pontos and n.get('fstype') and n.get('type') not in ('loop', 'rom', 'zram'):
                n['_ponto'] = '/' if '/' in pontos else sorted(pontos)[0]
                lista.append(n)
            anda(n.get('children') or [], n)
    anda(arvore, None)
    lista.sort(key=lambda n: n['_ponto'] != '/')   # estavel: o resto segue o lsblk

    def do_disco(n, campo):
        while n is not None:
            if n.get(campo):
                return n[campo]
            n = n['_pai']
        return ''

    saida = []
    for i, n in enumerate(lista[:24]):
        # %C e a letra; a marca de boot (':') o original so usa no DrvRep de
        # outros comandos, aqui a raiz ja e o C
        letra = chr(ord('C') + i)
        fs = FS.get(n['fstype'], n['fstype'].upper())
        tipo = TRANSPORTE.get(do_disco(n, 'tran'), 'UNKNOWN')
        try:
            maior, menor = (int(x) for x in n['maj:min'].split(':'))
        except (KeyError, ValueError):
            maior = menor = 0
        unidade = int(n.get('partn') or 0)
        # "%C %-8Z %-10Z %04X %04X %02X": letra, sistema de arquivos, tipo de
        # dispositivo, as duas portas ATA e a unidade. Sem portas no Linux:
        # maior e menor do dispositivo, e o numero da particao.
        saida.append('%s %-8s %-10s %04X %04X %02X' % (letra, fs[:8], tipo, maior, menor, unidade))
        modelo = do_disco(n, 'model').strip()
        if modelo:
            saida.append('Model#:%s' % modelo)
        inicio = setor(n['name'], 'start') or 0
        tamanho = setor(n['name'], 'size') or 0
        saida.append('%016X-%016X' % (inicio, inicio + max(tamanho, 1) - 1))
    return saida

def texto_boot():
    """As linhas, cada uma com quanto tempo o original levaria ate a proxima."""
    d = data_kernel()
    linhas = [('TempleOS V%5.3f\t%s %s' % (VERSAO, d.strftime('%m/%d/%y'), d.strftime('%H:%M:%S')), 0),
              ('', 0.25),                 # TimersInit, IntsInit
              ("Enable IRQ's", 0.2),      # Busy(2000), IntInit2, TimeCal, BlkDevsInitAll
              ("DskChg(':');", 0.05),
              ('', 0), ('Defined Drives:', 0)]
    linhas += [(l, 0.02) for l in discos()]
    linhas += [('Home Dir:"C:/Home"', 0.15),
               ('MultiCore Start', 0), ('', 0.25),
               ('Loading Compiler', 0)]
    return linhas

def expande_tab(s):
    """Como o RawPutChar: um espaco e mais ate a coluna ser multipla de 8."""
    r = ''
    for ch in s:
        if ch == '\t':
            r += ' '
            while len(r) % 8:
                r += ' '
        else:
            r += ch
    return r

def fundo_no_ar():
    """Se o fundo.py ja pintou a tela uma vez: ele poe o PID dele nesta
    propriedade da raiz. Estar na lista de janelas nao basta, a primeira
    pintura pode levar mais de um segundo. O PID tem de ser de um fundo.py
    vivo: a propriedade sobra de uma sessao anterior no mesmo X."""
    for pid in x11.propriedade(x11.RAIZ, '_TEMPLEOS_FUNDO_PINTADO')[:1]:
        try:
            return b'fundo.py' in open('/proc/%d/cmdline' % pid, 'rb').read()
        except OSError:
            pass
    return False

class Boot(Gtk.Window):
    def __init__(self, linhas):
        # POPUP = override-redirect: o xfwm4 nao poe moldura nem mexe nela
        super().__init__(type=Gtk.WindowType.POPUP)
        self.set_app_paintable(True)
        self.pendentes = [(expande_tab(t), espera) for t, espera in linhas]
        self.escritas = []
        self.inicio = time.monotonic()
        self.pronto_em = None
        self.cobre_tela()
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect('button-press-event', lambda *_: Gtk.main_quit())
        self.connect('draw', self.desenha)
        GLib.idle_add(self.proxima)
        GLib.timeout_add(100, self.confere)

    def cobre_tela(self):
        tela = Gdk.Screen.get_default()
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            w, h = tela.get_width(), tela.get_height()
        self.move(0, 0)
        self.resize(w, h)
        self.set_default_size(w, h)

    def proxima(self):
        if not self.pendentes:
            return False
        texto, espera = self.pendentes.pop(0)
        self.escritas.append(texto)
        self.queue_draw()
        if self.pendentes:
            GLib.timeout_add(max(1, int(espera * 1000)), self.proxima)
        return False

    def confere(self):
        # Janela nova de app ou a moldura do xfwm4 entram por cima: volta ao topo
        if self.get_window():
            self.get_window().raise_()
        self.cobre_tela()   # a resolucao pode mudar no meio do boot
        agora = time.monotonic() - self.inicio
        if self.pronto_em is None and not self.pendentes and fundo_no_ar():
            self.pronto_em = agora
        # um instante depois de o fundo aparecer, para ele ja ter pintado
        if (self.pronto_em is not None and agora >= max(MINIMO_S, self.pronto_em + 0.4)) \
                or agora >= MAXIMO_S:
            Gtk.main_quit()
            return False
        return True

    def desenha(self, _w, cr):
        cr.set_source_rgb(0, 0, 0)
        cr.paint()
        linhas = self.get_allocated_height() // C
        visiveis = self.escritas[-linhas:] if linhas > 0 else []
        for i, t in enumerate(visiveis):
            if t:
                escreve(cr, 0, i, para_glifos(t), WHITE, BLACK)
        return True

def main():
    if '--texto' in sys.argv:   # sem janela, para conferir
        for t, _ in texto_boot():
            print(expande_tab(t))
        return
    Boot(texto_boot()).show_all()
    Gtk.main()

if __name__ == '__main__':
    main()
