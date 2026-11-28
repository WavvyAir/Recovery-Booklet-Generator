#!/usr/bin/env python3
"""Create printable A5 recovery-code cards on landscape A4 paper.

Install: python -m pip install reportlab
Run without arguments for a local folder/paste GUI, or:
    python recovery_booklet.py codes.txt -o recovery.pdf
    python recovery_booklet.py codes.txt -o recovery.pdf --booklet
    python recovery_booklet_v3.py "R:\\Recovery Codes" -o "R:\\Booklets\\recovery.pdf" --booklet
Input: [Service name] followed by one code per line, or a directory containing
    Service/*.txt or Service/Account/*.txt (arbitrary nesting).
Folder input is heuristic: the GUI shows original files next to the editable
extraction for review. Use --accept-detected only after independent review.
All processing is local. The resulting PDF is NOT encrypted.
"""
import argparse
import os
from pathlib import Path
import re
import sys
from datetime import date
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

PAGE_W, PAGE_H = landscape(A4)
HALF = PAGE_W / 2


def parse(text):
    entries = []
    current = None
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        match = re.fullmatch(r'\[([^\[\]]+)\]', line.strip())
        if match:
            name = match.group(1).strip()
            if not name:
                raise ValueError(f'Empty service name at line {lineno}.')
            current = (name, [])
            entries.append(current)
        elif current is None:
            raise ValueError(f'Expected a [Service name] heading at line {lineno}.')
        else:
            # Preserve internal spaces, punctuation, capitalization and zeros.
            code = line.strip()
            if not code.isascii() or not code.isprintable():
                raise ValueError(f'Non-ASCII or non-printable code at line {lineno}.')
            current[1].append(code)
    if not entries:
        raise ValueError('No services found. Use [Service name] followed by codes.')
    for i, (name, codes) in enumerate(entries, 1):
        if not codes:
            raise ValueError(f'Service section {i} has no codes.')
        if len(codes) != len(set(codes)):
            raise ValueError(f'Service section {i} contains duplicate codes. Check the input.')
    return entries



# Folder mode: conservative, format-based extraction. Never alter the characters
# inside a candidate. Unknown lines remain visible in the source review pane.
# This is not an exhaustive list of provider-specific formats.
CODE_ATOM = r'[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*'
GROUPED_NUMBERS = re.compile(r'[0-9]{4} [0-9]{4}')
NUMBERED = re.compile(r'(?:^|(?<=\s))\d{1,3}[.)]\s+')
BULLET = re.compile(r'^\s*[-*•]\s+')
CODE_LABEL = re.compile(r'^\s*(?:backup|recovery|emergency|verification)(?:\s+access)?\s+codes?\s*:\s*(.+)$', re.I)


def plausible_token(token):
    if not re.fullmatch(CODE_ATOM, token):
        return False
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}|\d{2}-\d{2}-\d{4}', token):
        return False
    bare = token.replace('-', '').replace('_', '')
    # Avoid common plain words and identifiers. All-letter codes are ambiguous;
    # mixed-case or uppercase candidates still require human review.
    return 6 <= len(bare) <= 128 and (any(c.isdigit() for c in bare) or
           (bare.isupper() and len(bare) >= 8) or
           (bare.isalpha() and not bare.islower() and not bare.isupper() and not bare.istitle()) or
           ('-' in token and all(len(part) >= 3 for part in token.split('-'))))


def candidate_line(line):
    """Return candidates only when the entire remaining line looks code-like."""
    line = line.strip()
    if not line:
        return []
    label = CODE_LABEL.fullmatch(line)
    if label:
        line = label.group(1).strip()
    line = BULLET.sub('', line)
    # Numbered lists, including two numbered columns in Google-style exports.
    matches = list(NUMBERED.finditer(line))
    if matches and matches[0].start() == 0:
        chunks = [line[m.end():matches[i+1].start() if i+1 < len(matches) else len(line)].strip()
                  for i,m in enumerate(matches)]
        results = [candidate_line(chunk) for chunk in chunks]
        return [v for group in results for v in group] if all(results) else []
    # Numeric codes in 4+4 form; preserve the internal space. Multiple columns
    # may be separated by tabs or two or more spaces.
    columns = re.split(r'\t+| {2,}', line)
    if all(GROUPED_NUMBERS.fullmatch(c) or plausible_token(c) for c in columns):
        return columns
    # Some providers export codes as comma-separated or space-separated tokens.
    # Require every token to look like a code, so prose is never partially read.
    tokens = re.split(r'\s*,\s*|\s*;\s*|\s+', line)
    if len(tokens) > 1 and all(plausible_token(t) for t in tokens):
        return tokens
    return []


def read_source(path):
    data = path.read_bytes()
    # BOM-aware UTF-8/UTF-16; fail rather than guessing arbitrary encodings.
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16')
    return data.decode('utf-8-sig')


def scan_folder(root):
    root = Path(root).expanduser().resolve()
    if not root.is_dir():
        raise ValueError('Choose a recovery-code directory.')
    sources = []
    # Do not follow symlinked files or folders outside the workspace.
    paths = []
    for folder, dirs, names in os.walk(root, followlinks=False, onerror=lambda e: (_ for _ in ()).throw(e)):
        dirs[:] = sorted(d for d in dirs if not (Path(folder)/d).is_symlink())
        paths.extend(Path(folder)/name for name in names if Path(name).suffix.casefold() == '.txt')
    from collections import Counter
    folder_counts = Counter(path.parent for path in paths)
    for path in sorted(paths, key=lambda p: (p.relative_to(root).as_posix().casefold(), p.as_posix())):
        rel = path.relative_to(root)
        if path.is_symlink():
            raise ValueError(f'Symbolic link not supported: {rel}')
        parts = rel.parts[:-1]
        if not parts:
            # Also allow the selected directory to be a single service folder.
            parts = (root.name,)
        # Keep the folder-based heading for a single file. Distinguish multiple
        # exports in the same folder using their original filename stems.
        if folder_counts[path.parent] > 1:
            parts = (*parts, path.stem)
        title = ' / '.join(parts)
        if any(ch in title for ch in '[]\n\r'):
            raise ValueError(f'Folder names cannot contain brackets or line breaks: {rel}')
        try:
            raw = read_source(path)
        except UnicodeError:
            raise ValueError(f'Unsupported text encoding in {rel}. Save as UTF-8 or UTF-16 with BOM.') from None
        codes, ignored = [], []
        for lineno, line in enumerate(raw.splitlines(), 1):
            if not line.strip():
                continue
            found = candidate_line(line)
            if found:
                codes.extend(found)
            else:
                ignored.append(lineno)
        sources.append(dict(title=title, path=str(rel), raw=raw, codes=codes, ignored=ignored))
    if not sources:
        raise ValueError('No .txt files found under this directory.')
    titles = [item['title'].casefold() for item in sources]
    if len(titles) != len(set(titles)):
        raise ValueError('Duplicate service/account headings found. Rename the corresponding folders or files.')
    return sources


def folder_text(sources):
    return '\n\n'.join('[' + item['title'] + ']\n' + '\n'.join(item['codes']) for item in sources)


def validate_folder_review(text, sources):
    entries = parse(text)
    names = [name for name, _ in entries]
    expected = [s['title'] for s in sources]
    # Require every discovered file to be represented. This also catches an
    # accidentally deleted section or an empty extraction.
    missing = [name for name in expected if names.count(name) != 1]
    extra = [name for name in names if name not in expected]
    if missing or extra:
        raise ValueError('Keep exactly one section per discovered file. Check missing, duplicate or renamed headings.')
    return entries

def register_font(custom=None):
    if custom:
        candidates = [Path(custom).expanduser()]
    else:
        candidates = [
            Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts/consola.ttf',
            Path('/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf'),
            Path('/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf'),
            Path('/System/Library/Fonts/Supplemental/Andale Mono.ttf'),
        ]
    for p in candidates:
        if p.is_file():
            pdfmetrics.registerFont(TTFont('CodeMono', str(p)))
            return 'CodeMono'
    raise ValueError('No suitable code font found. Use --font with a local monospaced TTF (e.g. Consolas or OCR-B).')


def card_geometry(entry, font):
    name, codes = entry
    left = 14*mm
    right = HALF - 14*mm
    code_x = left + 19*mm
    available_width = right-code_x
    top = PAGE_H - 52*mm
    bottom = 26*mm
    row = min(32, (top-bottom)/max(1,len(codes)))
    max_units = max(pdfmetrics.stringWidth(code, font, 1) for code in codes)
    size = min(18, available_width/max_units, row*0.65)
    if size < 10:
        raise ValueError('A service has too many or too-long codes for a legible A5 card. Split it into separate named sections.')
    title = name.split(' / ', 1)[0]
    title_size = min(28, (right-left)/pdfmetrics.stringWidth(title, 'Helvetica-Bold', 1))
    if ' / ' in name:
        detail = name.split(' / ', 1)[1]
        if pdfmetrics.stringWidth(detail, 'Helvetica', 8) > right-left:
            raise ValueError('Account/subservice name is too long for the A5 card. Shorten the folder name.')
    if title_size < 12:
        raise ValueError('A service name is too long for an A5 card. Shorten its heading.')
    return left,right,code_x,top,row,size,title_size


def draw_card(c, entry, number, total, x, font, stamp):
    name,codes = entry
    left,right,code_x,top,row,size,title_size = card_geometry(entry,font)
    c.saveState()
    c.translate(x,0)
    c.setFillGray(.38)
    c.setFont('Helvetica-Bold',9)
    c.drawString(left,PAGE_H-17*mm,'RECOVERY CODES')
    c.setFillGray(0)
    c.setFont('Helvetica-Bold',title_size)
    title, sep, detail = name.partition(' / ')
    c.drawString(left,PAGE_H-30*mm,title)
    if sep:
        c.setFont('Helvetica',min(10,(right-left)/pdfmetrics.stringWidth(detail,'Helvetica',1)))
        c.setFillGray(.34)
        c.drawString(left,PAGE_H-35*mm,detail)
    c.setFont('Helvetica',10)
    c.setFillGray(.34)
    c.drawString(left,PAGE_H-(40 if sep else 38)*mm,f'{len(codes)} code' + ('s' if len(codes)!=1 else '') + '  /  Mark after use')
    c.setStrokeGray(.30)
    c.setLineWidth(.65)
    c.line(left,PAGE_H-43*mm,right,PAGE_H-43*mm)
    for i,code in enumerate(codes):
        y = top - i*row
        c.setStrokeGray(.40)
        c.setLineWidth(.65)
        box = min(10,row*.38)
        c.rect(left,y-1,box,box,stroke=1,fill=0)
        c.setFont('Helvetica',min(10,size*.75))
        c.setFillGray(.42)
        c.drawRightString(left+15*mm,y,f'{i+1:02d}')
        c.setFont(font,size)
        c.setFillGray(0)
        c.drawString(code_x,y,code)
    c.setStrokeGray(.55)
    c.setLineWidth(.45)
    c.line(left,20*mm,right,20*mm)
    c.setFont('Helvetica',8)
    c.setFillGray(.38)
    c.drawString(left,14*mm, f'PRIVATE  /  Prepared {stamp}')
    c.drawRightString(right,14*mm,f'{number:02d} / {total:02d}')
    c.restoreState()


def page_pairs(n, booklet):
    if not booklet:
        return [(i, i+1 if i+1<n else None) for i in range(0,n,2)]
    # Pad logical A5 pages to a multiple of four, then impose nested sheets.
    padded = ((n+3)//4)*4
    pairs = []
    for sheet in range(padded//4):
        pairs.extend([(padded-1-2*sheet,2*sheet),(2*sheet+1,padded-2-2*sheet)])
    return [tuple(i if i<n else None for i in pair) for pair in pairs]


def generate(text, output, custom_font=None, booklet=False, stamp=None):
    entries = parse(text)
    font = register_font(custom_font)
    for entry in entries:
        card_geometry(entry,font)  # Fail before writing any output.
    out = Path(output).expanduser()
    if out.exists():
        raise ValueError('Output already exists. Choose a different filename to avoid overwriting a backup.')
    # ReportLab writes the PDF directly; no plaintext intermediate files.
    c = canvas.Canvas(str(out), pagesize=(PAGE_W,PAGE_H), pageCompression=1)
    c.setTitle('Recovery cards')
    c.setAuthor('')
    c.setSubject('')
    stamp = stamp or date.today().isoformat()
    for pair in page_pairs(len(entries),booklet):
        for slot,idx in enumerate(pair):
            if idx is not None:
                draw_card(c,entries[idx],idx+1,len(entries),slot*HALF,font,stamp)
        # Small fold marks rather than a distracting full-height rule.
        c.setStrokeGray(.5)
        c.setLineWidth(.55)
        c.setDash(2,2)
        c.line(HALF,9*mm,HALF,19*mm)
        c.line(HALF,PAGE_H-19*mm,HALF,PAGE_H-9*mm)
        c.setDash()
        c.showPage()
    c.save()
    return len(entries)


def gui(initial_folder=None, initial_output=None, initial_font=None, initial_booklet=False, stamp=None):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    root=tk.Tk(); root.title('Recovery booklet - local PDF generator'); root.geometry('1080x720')
    outer=ttk.Frame(root,padding=16); outer.pack(fill='both',expand=True)
    ttk.Label(outer,text='Recovery booklet',font=('Segoe UI',18,'bold')).pack(anchor='w')
    ttk.Label(outer,text='1. Choose the folder containing your service folders (all .txt files are imported).\n2. Compare the editable codes on the left with the original on the right. Correct any mistakes.\n3. Click Mark this file reviewed / next for every file, then Generate PDF.').pack(anchor='w',pady=(8,10))
    sources=[]
    folder_path=None
    selected=tk.StringVar(value='')
    status=tk.StringVar(value='Manual input mode')
    verified=set()
    panes=ttk.Panedwindow(outer,orient='horizontal'); panes.pack(fill='both',expand=True)
    edit=ttk.Frame(panes); source=ttk.Frame(panes)
    panes.add(edit,weight=1); panes.add(source,weight=1)
    ttk.Label(edit,text='Editable PDF input (one code per line)').pack(anchor='w')
    text=tk.Text(edit,wrap='none',undo=False,font=('Consolas',11)); text.pack(fill='both',expand=True)
    ttk.Label(source,text='Original file — read only').pack(anchor='w')
    chooser=ttk.Combobox(source,textvariable=selected,state='readonly'); chooser.pack(fill='x',pady=3)
    raw=tk.Text(source,wrap='none',undo=False,font=('Consolas',11),state='disabled',exportselection=False); raw.pack(fill='both',expand=True)
    def copy_source_selection(event=None):
        # Explicit copy works even when the original text widget is disabled.
        if raw.tag_ranges('sel'):
            root.clipboard_clear()
            root.clipboard_append(raw.get('sel.first','sel.last'))
        elif event is None:
            messagebox.showinfo('Copy selection','Select the desired code in the right panel first.')
        return 'break'
    raw.bind('<Control-c>',copy_source_selection)
    raw.bind('<Control-C>',copy_source_selection)
    raw.bind('<<Copy>>',copy_source_selection)
    copy_menu=tk.Menu(raw,tearoff=False)
    copy_menu.add_command(label='Copy selected text',command=copy_source_selection)
    def show_copy_menu(event):
        try: copy_menu.tk_popup(event.x_root,event.y_root)
        finally: copy_menu.grab_release()
        return 'break'
    raw.bind('<Button-3>',show_copy_menu)
    for widget, parent in ((text,edit),(raw,source)):
        scroll=ttk.Scrollbar(parent,orient='horizontal',command=widget.xview)
        widget.configure(xscrollcommand=scroll.set); scroll.pack(fill='x')
    raw.tag_configure('ignored',background='#fff0c4',foreground='#222222')
    summary=tk.StringVar(value='Select a folder to inspect its source files.')
    ttk.Label(source,textvariable=summary,wraplength=490).pack(anchor='w',pady=4)
    def refresh_status():
        status.set(f'{len(sources)} files | {len(verified)}/{len(sources)} reviewed' if sources else 'Manual input mode')
    def show_source(*_):
        i=chooser.current()
        if i<0 or i>=len(sources): return
        item=sources[i]
        pos=text.search('['+item['title']+']','1.0',stopindex='end',exact=True)
        if pos: text.yview(pos)
        raw.configure(state='normal'); raw.delete('1.0','end'); raw.insert('1.0',item['raw'])
        for n in item['ignored']:
            raw.tag_add('ignored',f'{n}.0',f'{n}.end')
        raw.configure(state='disabled')
        summary.set(f"{item['path']} | {len(item['codes'])} initially detected | {len(item['ignored'])} nonblank lines not detected (highlighted)." + (' Reviewed.' if i in verified else ''))
    chooser.bind('<<ComboboxSelected>>',show_source)
    def mark_reviewed():
        i=chooser.current()
        if i>=0 and sources:
            verified.add(i); refresh_status(); show_source()
            if i+1<len(sources): chooser.current(i+1); show_source()
    review_bar=ttk.Frame(source); review_bar.pack(fill='x')
    ttk.Button(review_bar,text='Copy selected text',command=copy_source_selection).pack(side='left',padx=(0,6))
    ttk.Button(review_bar,text='Mark this file reviewed / next',command=mark_reviewed).pack(side='left')
    def load_folder(path):
        nonlocal sources,folder_path
        try: loaded=scan_folder(path)
        except (OSError,ValueError) as exc:
            messagebox.showerror('Cannot scan folder',str(exc)); return
        sources=loaded; folder_path=Path(path).resolve(); verified.clear()
        text.delete('1.0','end'); text.insert('1.0',folder_text(sources)); text.edit_modified(False)
        chooser.configure(values=[s['title'] for s in sources]); chooser.current(0); show_source(); refresh_status()
    def choose_folder():
        path=filedialog.askdirectory(initialdir=str(folder_path) if folder_path else None)
        if path:
            if text.get('1.0','end-1c').strip() and not messagebox.askyesno('Replace input','Replace the current editable input?'): return
            load_folder(path)
    def clear_input():
        nonlocal sources,folder_path
        if not messagebox.askyesno('Clear input','Clear the current input and review state?'): return
        sources=[]; folder_path=None; verified.clear(); text.delete('1.0','end'); chooser.set(''); chooser.configure(values=[])
        raw.configure(state='normal'); raw.delete('1.0','end'); raw.configure(state='disabled'); summary.set('Manual input mode.'); refresh_status()
    bar1=ttk.Frame(outer); bar1.pack(fill='x',pady=7)
    ttk.Button(bar1,text='Choose recovery folder...',command=choose_folder).pack(side='left')
    ttk.Label(bar1,textvariable=status).pack(side='left',padx=10)
    booklet=tk.BooleanVar(value=initial_booklet)
    ttk.Checkbutton(outer,text='Booklet imposition (double-sided, fold and nest sheets)',variable=booklet).pack(anchor='w',pady=5)
    font_path=tk.StringVar(value=initial_font or '')
    def choose_font():
        p=filedialog.askopenfilename(filetypes=[('TrueType font','*.ttf')]);
        if p: font_path.set(p)
    bar=ttk.Frame(outer); bar.pack(fill='x')
    ttk.Button(bar,text='Choose custom font...',command=choose_font).pack(side='left')
    def export():
        content=text.get('1.0','end-1c')
        try:
            if sources:
                if len(verified)!=len(sources): raise ValueError('Review each original file before exporting. Check highlighted lines and edit the extracted list if necessary.')
                validate_folder_review(content,sources)
                if not messagebox.askyesno('Confirm review','Have you compared every code against the original files, including the highlighted lines, and checked the count for each account?'): return
            else: parse(content)
            opts={'defaultextension':'.pdf','filetypes':[('PDF','*.pdf')]}
            if initial_output:
                opts.update(initialdir=str(Path(initial_output).resolve().parent),initialfile=Path(initial_output).name)
            elif folder_path:
                opts.update(initialdir=str(folder_path),initialfile='recovery.pdf')
            p=filedialog.asksaveasfilename(**opts)
            if not p: return
            n=generate(content,p,font_path.get() or None,booklet.get(),stamp)
            messagebox.showinfo('PDF created',f'{n} recovery cards created. Keep the plaintext PDF secure. No separate input file was created.')
        except Exception as exc:
            messagebox.showerror('Cannot create PDF',str(exc))
    ttk.Button(bar,text='Generate PDF...',command=export).pack(side='right')
    ttk.Button(bar,text='Clear input',command=clear_input).pack(side='right',padx=8)
    if initial_folder: load_folder(initial_folder)
    root.mainloop()


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('input',nargs='?',help='Recovery folder, UTF-8 text file, or - for standard input')
    p.add_argument('-o','--output',type=Path,help='Output PDF path (must not already exist)')
    p.add_argument('--booklet',action='store_true',help='Impose pages for duplex folding and nesting')
    p.add_argument('--font',help='Path to a local monospaced TrueType font')
    p.add_argument('--date',help='Prepared date, YYYY-MM-DD')
    p.add_argument('--accept-detected',action='store_true',help='Folder only: skip GUI review (only use after independently verifying extraction)')
    args=p.parse_args()
    if args.input is None:
        if args.output or args.font or args.booklet or args.date or args.accept_detected: p.error('Provide an input file or run without options for GUI.')
        gui(); return
    try:
        if args.date: date.fromisoformat(args.date)
        folder = args.input != '-' and Path(args.input).is_dir()
        if folder and not args.accept_detected:
            gui(args.input,args.output,args.font,args.booklet,args.date); return
        if args.accept_detected and not folder: p.error('--accept-detected is for folder input only')
        if not args.output: p.error('Specify -o OUTPUT.pdf')
        if args.input!='-' and Path(args.input).resolve()==args.output.resolve():
            raise ValueError('Input and output must be different files.')
        if folder:
            sources=scan_folder(args.input)
            text=folder_text(sources)
            validate_folder_review(text,sources)
            print('WARNING: heuristic folder extraction; verify against originals before relying on the PDF.',file=sys.stderr)
            for item in sources:
                print(f"{item['path']}: {len(item['codes'])} candidates, {len(item['ignored'])} unrecognized nonblank lines")
        else:
            text=sys.stdin.read() if args.input=='-' else Path(args.input).read_text(encoding='utf-8-sig')
        n=generate(text,args.output,args.font,args.booklet,args.date)
        print(f'Created {n} recovery cards. Output PDF contains plaintext secrets.')
    except (ValueError,OSError) as exc:
        p.exit(1,f'Error: {exc}\n')

if __name__=='__main__':
    main()
