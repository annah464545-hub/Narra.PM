"""Narra.Photo&Movie (Narra.PM) - simple photo/movie viewer & light editor."""
import bisect, math, os, re, shutil, subprocess, sys
from pathlib import Path
from PyQt6.QtCore import Qt, QRect, QPoint, QPointF, QSize, QUrl, QFile, QFileInfo, QTimer
from PyQt6.QtGui import QPixmap, QPainter, QPen, QColor, QFont, QIcon, QImage, QImageReader, QPalette, QTransform, QAction, QPolygon, QPainterPath
from PyQt6.QtWidgets import (QApplication, QMainWindow, QLabel, QFileDialog, QToolBar,
    QMessageBox, QInputDialog, QDockWidget, QTabWidget, QTreeWidget, QTreeWidgetItem, QColorDialog, QSlider, QWidget, QVBoxLayout, QBoxLayout, QHBoxLayout, QPushButton, QDialog, QSpinBox, QDialogButtonBox, QPlainTextEdit, QLabel as _QL)
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
from PyQt6.QtMultimediaWidgets import QVideoWidget

VERSION = '0.1.80'
RAW = {'.cr2','.cr3','.nef','.arw','.dng','.orf','.rw2','.raf','.pef','.srw','.x3f','.erf','.kdc','.mrw','.nrw','.rwl','.iiq','.3fr','.fff'}
IMG = {'.jpg','.jpeg','.png','.bmp','.gif','.webp','.tif','.tiff','.heic','.heif','.avif','.ico','.ppm','.pgm','.pbm','.pnm','.tga','.dds','.jp2','.j2k','.jpf','.jpx','.pcx','.sgi','.xbm','.xpm'} | RAW
VID = {'.mp4','.mkv','.mov','.avi','.webm','.wmv','.m4v'}

def toolbar_icon(kind, color):
    # 上部メニューの記号は文字のままではフォント次第で小さく見える（特に戻す・回転・切り取り）ため、
    # 36px表示でも同じ大きさに見えるよう線画アイコンとして描く。色はテーマの文字色に合わせる。
    pm = QPixmap(144, 144); pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.scale(2, 2)
    pen = QPen(color, 3.5); pen.setCapStyle(Qt.PenCapStyle.RoundCap); pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen); p.setBrush(Qt.BrushStyle.NoBrush)
    def line(pts, w=3.5):
        pen.setWidthF(w); p.setPen(pen)
        path = QPainterPath(QPointF(*pts[0]))
        for pt in pts[1:]: path.lineTo(QPointF(*pt))
        p.drawPath(path)
    if kind == 'file':
        line([(20,64),(20,8),(44,8),(54,20),(54,64),(20,64)]); line([(44,8),(44,20),(54,20)])
        for y in (34,44,54): line([(28,y),(46,y)], 2.5)
    elif kind in ('prev','next'):
        p.setBrush(color)
        pts = [(48,14),(24,36),(48,58)] if kind == 'prev' else [(24,14),(48,36),(24,58)]
        p.drawPolygon(QPolygon([QPoint(*pt) for pt in pts]))
    elif kind == 'undo':
        pts = [(20,28),(42,28)] + [(42+12*math.sin(a), 40-12*math.cos(a)) for a in (i/16*math.pi/2 for i in range(1,17))]
        line(pts); line([(34,16),(18,28),(34,40)])
    elif kind == 'rotate':
        pts = [(36+19*math.cos(math.radians(a)), 38-19*math.sin(math.radians(a))) for a in range(30,-271,-5)]
        line(pts)
        (ex,ey),(px,py) = pts[-1], pts[-3]; tx,ty = ex-px, ey-py; n = math.hypot(tx,ty); tx,ty = tx/n, ty/n
        tip = (ex+tx*7, ey+ty*7)
        for sg in (1,-1): line([tip, (tip[0]-tx*12-ty*7*sg, tip[1]-ty*12+tx*7*sg)])
    elif kind == 'crop':
        p.drawEllipse(QPointF(24,52), 7, 7); p.drawEllipse(QPointF(24,20), 7, 7)
        line([(29,47),(56,16)], 3); line([(29,25),(56,56)], 3)
    elif kind == 'copy':
        line([(12,12),(44,12),(44,44),(12,44),(12,12)]); line([(28,28),(60,28),(60,60),(28,60),(28,28)])
    elif kind == 'trash':
        line([(14,20),(58,20)]); line([(30,20),(30,12),(42,12),(42,20)])
        line([(20,26),(52,26),(48,62),(24,62),(20,26)])
        for x in (30,36,42): line([(x,34),(x,54)], 2.5)
    elif kind == 'detach':
        p.drawRoundedRect(8,8,34,34,6,6); p.drawRoundedRect(30,30,34,34,6,6)
        line([(36,14),(14,36)]); line([(14,24),(14,36),(26,36)])
        line([(36,58),(58,36)]); line([(46,36),(58,36),(58,48)])
    p.end(); return QIcon(pm)

def find_ffmpeg():
    # Narra.TV for Win と同じ順: exeと同じフォルダ → ffmpegフォルダ → PATH
    base = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).parent
    for cand in (base / 'ffmpeg.exe', base / 'ffmpeg' / 'ffmpeg.exe', base / 'ffmpeg'):
        if cand.is_file(): return str(cand)
    return shutil.which('ffmpeg')

def _blend_runs(buf, bpl, runs, fill):
    # 塗る範囲を「行ごとの区間」で受け取り、区間単位で一括ブレンドする。
    # 1ピクセルずつのPythonループだと大きな写真で数秒固まるため。
    alpha = fill.alpha()
    if alpha >= 255:
        fb = bytes((fill.blue(), fill.green(), fill.red(), 255))
        for y, x0, x1 in runs:
            o = y * bpl + x0 * 4; buf[o:o + (x1 - x0 + 1) * 4] = fb * (x1 - x0 + 1)
        return
    luts = [bytes((c * alpha + v * (255 - alpha)) // 255 for v in range(256))
            for c in (fill.blue(), fill.green(), fill.red())]
    for y, x0, x1 in runs:
        n = x1 - x0 + 1; o = y * bpl + x0 * 4; end = o + n * 4
        for ch in range(3):
            buf[o + ch:end:4] = bytes(buf[o + ch:end:4]).translate(luts[ch])
        buf[o + 3:end:4] = b'\xff' * n

class Canvas(QLabel):
    def __init__(self, win):
        super().__init__(); self.win = win
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet('background:#111;color:#fff')
        self.pix = None; self.pm = None; self.mode = None; self.start = None; self.cur = None
        self.pen_color = QColor('#ff0000'); self.pen_w = 3; self.pen_style = Qt.PenStyle.SolidLine; self.zoom = 1.0
        self.pan = QPoint(0, 0); self._pan_from = None; self.shape_angle = 0; self.wave_width = 80; self.wave_pitch = 200;  # 幅=山頂から谷底までの全幅px、ピッチ=山から次の山までの距離px
        self.fill = False; self.fill_color = QColor(self.pen_color)  # 色は線・文字・塗りで兼用（透過率はfill_colorのalphaで保持）
        self.text_size = None; self.text_angle = 0; self.preview_angle = None; self.preview_text = None; self.pending_text = None; self.mouse_img = None; self.text_pos = None; self._text_drag = None; self.last_draw = None; self.last_fill = None; self.crop_rect = None; self._crop_drag = None; self._crop_move = None; self.crop_aspect = None
    def set_pix(self, pix):
        self.pix = pix; self.update_view()
    def can_pan(self):
        return bool(self.pm) and (self.pm.width() > self.width() or self.pm.height() > self.height())
    def crop_initial(self):
        r = self.pix.rect()
        if not self.crop_aspect: return QRect(r)
        w = r.width(); h = int(w / self.crop_aspect)
        if h > r.height():
            h = r.height(); w = int(h * self.crop_aspect)
        return QRect((r.width()-w)//2, (r.height()-h)//2, w, h)
    def update_view(self):
        if self.pix:
            self.pm = self.pix.scaled(max(1,int(self.pix.width()*self.zoom)), max(1,int(self.pix.height()*self.zoom)),
                                      Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self._clamp_pan(); self.update()
            if hasattr(self.win, 'zoom_spin'):
                pct = max(1, round(self.pm.width() / self.pix.width() * 100))
                self.win.zoom_spin.blockSignals(True); self.win.zoom_spin.setValue(pct); self.win.zoom_spin.blockSignals(False)
    def _origin(self):
        if not self.pm: return 0, 0
        return (self.width()-self.pm.width())//2 + self.pan.x(), (self.height()-self.pm.height())//2 + self.pan.y()
    def _clamp_pan(self):
        if not self.pm: return
        mx = max(0, (self.pm.width()-self.width())//2); my = max(0, (self.pm.height()-self.height())//2)
        self.pan = QPoint(max(-mx, min(mx, self.pan.x())), max(-my, min(my, self.pan.y())))
    def eff_width(self):
        return max(1, int(self.pen_w * max(1, min(self.pix.width(), self.pix.height()) // 1000))) if self.pix else self.pen_w
    def resizeEvent(self, e): super().resizeEvent(e); self.update_view()
    def _to_img(self, p):
        if not self.pix or not self.pm: return p
        ox, oy = self._origin()
        x = (p.x()-ox) * self.pix.width() / max(self.pm.width(),1)
        y = (p.y()-oy) * self.pix.height() / max(self.pm.height(),1)
        return QPoint(int(x), int(y))
    def mousePressEvent(self, e):
        if getattr(self,'move_mode',False) and self.mode not in ('fill','erase_part','erase_pen','crop') and self.last_draw and self.pix:
            self._move_from=self._to_img(e.position().toPoint()); return
        if self.pending_text and self.pix:
            self._text_drag = (self._to_img(e.position().toPoint()), QPoint(self.text_pos)); return
        if self.mode == 'crop' and self.crop_rect is not None:
            pt = self._to_img(e.position().toPoint()); r = self.crop_rect; tol = max(8, self.pix.width()//50)
            edges = []
            if abs(pt.x()-r.left()) < tol: edges.append('l')
            if abs(pt.x()-r.right()) < tol: edges.append('r')
            if abs(pt.y()-r.top()) < tol: edges.append('t')
            if abs(pt.y()-r.bottom()) < tol: edges.append('b')
            self._crop_drag = ''.join(edges) or None
            if not self._crop_drag and r.contains(pt):
                self._crop_move = (pt, QRect(r))
            return
        if self.mode == 'erase_part' and self.pix:
            self.erase_part(self._to_img(e.position().toPoint())); return
        if self.mode == 'erase_pen' and self.pix:
            self.win.undo_stack.append((QPixmap(self.pix), self.win.dirty)); self._erasing=True; self._erase_last=self._to_img(e.position().toPoint()); self.erase_at(self._erase_last); return
        if self.mode == 'fill' and self.pix:
            self.flood_fill(self._to_img(e.position().toPoint())); return
        if self.mode and self.pix:
            self.start = self._to_img(e.position().toPoint()); self.cur = self.start
        elif self.pix and self.can_pan():
            self._pan_from = (e.position().toPoint(), QPoint(self.pan))
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
    def mouseDoubleClickEvent(self, e):
        if self.mode == 'crop' and self.crop_rect is not None and self.pix:
            r = self.crop_rect.intersected(self.pix.rect()); self.crop_rect = None; self.mode = None
            self.start = None; self.cur = None
            base=getattr(self,'base_pix',None)
            if base and base.size()==self.pix.size(): self.base_pix=base.copy(r)
            self.win.set_image_pix(self.pix.copy(r)); self.win.refresh_cursor()
            self.win.statusBar().showMessage('切り取りました')
    def erase_at(self, pt):
        base=getattr(self,'base_pix',None)
        if not base or base.size()!=self.pix.size():
            self.win.statusBar().showMessage('この画像では消去できません（元画像がありません）'); return
        r=max(2,self.pen_w*2)
        pix=QPixmap(self.pix); p=QPainter(pix)
        path=QPainterPath(); path.addEllipse(QPointF(pt),r,r); p.setClipPath(path)
        p.drawPixmap(0,0,base); p.end(); self.set_pix(pix); self.win.dirty=True
    def erase_part(self, pt):
        base=getattr(self,'base_pix',None)
        if not base or base.size()!=self.pix.size():
            self.win.statusBar().showMessage('この画像では消去できません（元画像がありません）'); return
        img=self.pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        bimg=base.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        w,h=img.width(),img.height()
        if not img.rect().contains(pt): return
        def diff(x,y): return img.pixel(x,y)!=bimg.pixel(x,y)
        if not diff(pt.x(),pt.y()): return
        seen=set(); stack=[(pt.x(),pt.y())]
        while stack:
            x,y=stack.pop()
            if (x,y) in seen or not (0<=x<w and 0<=y<h) or not diff(x,y): continue
            seen.add((x,y)); stack += [(x+1,y),(x-1,y),(x,y+1),(x,y-1)]
        for x,y in seen: img.setPixel(x,y,bimg.pixel(x,y))
        self.win.set_image_pix(QPixmap.fromImage(img))
    def flood_fill(self, pt):
        # 描いた図形の内側は、元画像の図柄を拾わず図形の形そのもので塗る
        ld = self.last_draw
        if ld and ld[3] in ('ellipse','rect','triangle','pentagon','star','balloon','heart'):
            base, a, b, mode, angle, color, style = ld[:7]
            if QRect(a, b).normalized().contains(pt):
                fc = QColor(self.fill_color); fc.setAlpha(255); self.fill_color = fc
                self.last_draw = (base, a, b, mode, angle, color, style, True, QColor(fc)) + tuple(ld[9:])
                pix = QPixmap(base); painter = QPainter(pix)
                pen = QPen(color, self.eff_width(), style); pen.setCapStyle(Qt.PenCapStyle.RoundCap); painter.setPen(pen)
                if angle:
                    ctr = QRect(a, b).normalized().center(); painter.translate(ctr.x(), ctr.y()); painter.rotate(angle); painter.translate(-ctr.x(), -ctr.y())
                old_mode, old_fill = self.mode, self.fill
                self.mode = mode; self.fill = True; self.draw_shape(painter, a, b, self.head_len())
                self.mode, self.fill = old_mode, old_fill; painter.end()
                self.win.set_image_pix(pix, keep_last=True)
                self.win.statusBar().showMessage('図形の内側をしっかり塗りつぶしました')
                return
        base_pix = QPixmap(self.pix)
        img = self.pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        if not img.rect().contains(pt): return
        target = img.pixelColor(pt); fill = QColor(self.fill_color)
        # 塗りつぶしは毎回しっかり塗る所から始める。前回の透過率や、色を
        # 選ぶ順番で半透明のまま残ると「透けてしまう」ため、ここで不透明に
        # 戻す。透けさせたい場合は塗った後に「透過率」で実際の塗った部分を
        # 見ながら調整する（スライダーは0%から始まる）。
        fill.setAlpha(255); self.fill_color = QColor(fill)
        if target == fill:
            self.win.statusBar().showMessage('すでに同じ色です'); return
        # 1ピクセルずつの探索だと大きい写真で数秒固まるため、行ごとの
        # 「同じ色の区間」を一括で求め、区間同士のつながりで塗る範囲を決める
        w, h, bpl = img.width(), img.height(), img.bytesPerLine()
        ptr = img.bits(); ptr.setsize(img.sizeInBytes()); data = memoryview(ptr)
        tb, tg, tr = target.blue(), target.green(), target.red()
        luts = [bytes(1 if abs(v - t) <= 30 else 0 for v in range(256)) for t in (tb, tg, tr)]
        row_runs = []
        for y in range(h):
            row = data[y * bpl:y * bpl + w * 4]; m = None
            for ch in range(3):
                i = int.from_bytes(bytes(row[ch::4]).translate(luts[ch]), 'little')
                m = i if m is None else (m & i)
            row_runs.append([(mm.start(), mm.end() - 1)
                             for mm in re.finditer(b'\x01+', m.to_bytes(w, 'little'))])
        starts = [[r[0] for r in runs] for runs in row_runs]
        ends = [[r[1] for r in runs] for runs in row_runs]
        def overlapping(y, x0, x1):
            # y行で [x0, x1] と重なる区間の番号を返す（上下のつながり判定用）
            return range(bisect.bisect_left(ends[y], x0),
                         bisect.bisect_right(starts[y], x1))
        seed = [i for i, (x0, x1) in enumerate(row_runs[pt.y()]) if x0 <= pt.x() <= x1]
        if not seed: return
        visited = {(pt.y(), seed[0])}; stack = [(pt.y(), seed[0])]; comp = []
        bx0 = bx1 = pt.x(); by0 = by1 = pt.y()
        while stack:
            y, i = stack.pop(); x0, x1 = row_runs[y][i]; comp.append((y, x0, x1))
            bx0 = min(bx0, x0); bx1 = max(bx1, x1); by0 = min(by0, y); by1 = max(by1, y)
            for yy in (y - 1, y + 1):
                if 0 <= yy < h:
                    for j in overlapping(yy, x0, x1):
                        if (yy, j) not in visited:
                            visited.add((yy, j)); stack.append((yy, j))
        # 線で囲まれた内側を塗った場合、内側の文字など色の違う部分は同色の
        # 探索では届かずに残り、透過率0%でも透けて見えてしまう。塗れた範囲に
        # 囲まれた「穴」も同じ塗り方で埋める。塗れた範囲が画像の端に触れて
        # いる場合（空や背景を塗った場合など）は、囲まれた内側ではないので
        # 穴埋めはしない。
        if bx0 > 0 and by0 > 0 and bx1 < w - 1 and by1 < h - 1:
            comp.sort()
            gaps = {}  # 行 -> 塗れた区間の「すき間」の区間リスト
            ci = 0
            for y in range(by0, by1 + 1):
                cur = bx0; row_gaps = []
                while ci < len(comp) and comp[ci][0] == y:
                    _, x0, x1 = comp[ci]; ci += 1
                    if x0 > cur: row_gaps.append((cur, x0 - 1))
                    cur = max(cur, x1 + 1)
                if cur <= bx1: row_gaps.append((cur, bx1))
                gaps[y] = row_gaps
            # 範囲のふちに接するすき間は「外側」。それ以外が囲まれた穴
            outside = set(); stack = []
            for y in range(by0, by1 + 1):
                for i, (x0, x1) in enumerate(gaps[y]):
                    if y in (by0, by1) or x0 == bx0 or x1 == bx1:
                        outside.add((y, i)); stack.append((y, i))
            gap_starts = {y: [g[0] for g in gaps[y]] for y in gaps}
            gap_ends = {y: [g[1] for g in gaps[y]] for y in gaps}
            while stack:
                y, i = stack.pop(); x0, x1 = gaps[y][i]
                for yy in (y - 1, y + 1):
                    if by0 <= yy <= by1:
                        for j in range(bisect.bisect_left(gap_ends[yy], x0),
                                       bisect.bisect_right(gap_starts[yy], x1)):
                            if (yy, j) not in outside:
                                outside.add((yy, j)); stack.append((yy, j))
            for y in range(by0, by1 + 1):
                for i, (x0, x1) in enumerate(gaps[y]):
                    if (y, i) not in outside:
                        comp.append((y, x0, x1))
        if bx0 > 0 and by0 > 0 and bx1 < w - 1 and by1 < h - 1:
            rows = {}
            for y, x0, x1 in comp:
                rows.setdefault(y, []).append((x0, x1))
            for y, spans in rows.items():
                comp.append((y, min(a for a,b in spans), max(b for a,b in spans)))
        # 境界のぼやけたピクセル（アンチエイリアスの縁）も塗る。ただし
        # 囲んでいる線そのもの（元の色と大きく違うピクセル）までは塗らない
        # ので、線が1ピクセルずつ削れて細くなることはない。
        seen = bytearray(w * h)
        for y, x0, x1 in comp:
            seen[y * w + x0:y * w + x1 + 1] = b'\x01' * (x1 - x0 + 1)
        dil = bytearray(seen)
        row_mask = (1 << (8 * w)) - 1  # 右端からあふれた分を捨てる
        y_lo, y_hi = max(0, by0 - 1), min(h - 1, by1 + 1)
        for y in range(y_lo, y_hi + 1):
            i = int.from_bytes(bytes(seen[y * w:(y + 1) * w]), 'little')
            d = i | (i << 8) | (i >> 8)
            if y > 0: d |= int.from_bytes(bytes(seen[(y - 1) * w:y * w]), 'little')
            if y < h - 1: d |= int.from_bytes(bytes(seen[(y + 1) * w:(y + 2) * w]), 'little')
            d &= row_mask
            dil[y * w:(y + 1) * w] = d.to_bytes(w, 'little')
            cand = (d ^ i).to_bytes(w, 'little')  # 新しく増えた境界候補だけ
            for m in re.finditer(b'\x01', cand):
                x = m.start(); o = y * bpl + x * 4
                if False:
                    dil[y * w + x] = 0  # 線そのものは塗らない
        runs = []
        for y in range(y_lo, y_hi + 1):
            runs += [(y, m.start(), m.end() - 1)
                     for m in re.finditer(b'\x01+', bytes(dil[y * w:(y + 1) * w]))]
        img = base_pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        ptr = img.bits(); ptr.setsize(img.sizeInBytes()); data = memoryview(ptr)
        buf = bytearray(data); _blend_runs(buf, img.bytesPerLine(), runs, fill); data[:] = buf
        self.last_fill = (base_pix, runs, QColor(fill))
        self.win.set_image_pix(QPixmap.fromImage(img), keep_fill=True)
        self.win.statusBar().showMessage('しっかり塗りつぶしました。透けさせたい時は「透過率」で調整できます（「戻す」で戻せます）')
    def mouseMoveEvent(self, e):
        if self.mode == 'crop' and self.crop_rect is not None and self.pix:
            pt = self._to_img(e.position().toPoint()); r = self.crop_rect; tol = max(8, self.pix.width()//50)
            horiz = abs(pt.x()-r.left()) < tol or abs(pt.x()-r.right()) < tol
            vert = abs(pt.y()-r.top()) < tol or abs(pt.y()-r.bottom()) < tol
            if horiz and vert:
                corner = (abs(pt.x()-r.left()) < tol) == (abs(pt.y()-r.top()) < tol)
                self.setCursor(Qt.CursorShape.SizeFDiagCursor if corner else Qt.CursorShape.SizeBDiagCursor)
            elif horiz: self.setCursor(Qt.CursorShape.SizeHorCursor)
            elif vert: self.setCursor(Qt.CursorShape.SizeVerCursor)
            elif r.contains(pt): self.setCursor(Qt.CursorShape.SizeAllCursor)
            else: self.setCursor(Qt.CursorShape.ArrowCursor)
        if self.pending_text and self._text_drag:
            at, pos0 = self._text_drag
            np = pos0 + (self._to_img(e.position().toPoint()) - at)
            self.text_pos = QPoint(max(0, min(self.pix.width(), np.x())), max(0, min(self.pix.height(), np.y())))
            self.start = self.text_pos; self.update(); return
        if self._crop_move:
            pt = self._to_img(e.position().toPoint()); at, r0 = self._crop_move
            left = max(0, min(r0.left() + pt.x() - at.x(), self.pix.width() - r0.width()))
            top = max(0, min(r0.top() + pt.y() - at.y(), self.pix.height() - r0.height()))
            self.crop_rect = QRect(left, top, r0.width(), r0.height())
            self.start = self.crop_rect.topLeft(); self.cur = self.crop_rect.bottomRight(); self.update(); return
        if self._crop_drag:
            pt = self._to_img(e.position().toPoint()); r = QRect(self.crop_rect); d = self._crop_drag
            if self.crop_aspect:
                asp = self.crop_aspect; cands = []
                if 'l' in d: cands.append(r.right() - pt.x() + 1)
                if 'r' in d: cands.append(pt.x() - r.left() + 1)
                if 't' in d: cands.append((r.bottom() - pt.y() + 1) * asp)
                if 'b' in d: cands.append((pt.y() - r.top() + 1) * asp)
                w = max(cands, key=lambda v: abs(v - r.width())) if len(cands) > 1 else cands[0]
                avail_w = r.right() + 1 if 'l' in d else self.pix.width() - r.left()
                avail_h = r.bottom() + 1 if 't' in d else self.pix.height() - r.top()
                w = int(max(max(10, int(10 * asp)), min(w, avail_w, avail_h * asp)))
                h = int(round(w / asp))
                left = r.right() - w + 1 if 'l' in d else r.left()
                top = r.bottom() - h + 1 if 't' in d else r.top()
                left = max(0, min(left, self.pix.width() - w)); top = max(0, min(top, self.pix.height() - h))
                r = QRect(left, top, w, h)
            else:
                if 'l' in d: r.setLeft(max(0, min(pt.x(), r.right()-10)))
                if 'r' in d: r.setRight(min(self.pix.width()-1, max(pt.x(), r.left()+10)))
                if 't' in d: r.setTop(max(0, min(pt.y(), r.bottom()-10)))
                if 'b' in d: r.setBottom(min(self.pix.height()-1, max(pt.y(), r.top()+10)))
            self.crop_rect = r; self.start = r.topLeft(); self.cur = r.bottomRight(); self.update(); return
        if getattr(self,'_move_from',None) is not None:
            pt=self._to_img(e.position().toPoint()); d=pt-self._move_from; self._move_from=pt
            ld=self.last_draw
            free=[q+d for q in ld[9]] if len(ld)>9 and ld[9] else (ld[9] if len(ld)>9 else None)
            self.last_draw=(ld[0],ld[1]+d,ld[2]+d)+ld[3:9]+(free,)+ld[10:]
            self.win.apply_style(self.pen_style); return
        if getattr(self,'_erasing',False):
            pt=self._to_img(e.position().toPoint()); last=getattr(self,'_erase_last',pt)
            # 速くドラッグしても点々にならないよう、前の位置から線状に消す
            dist=max(abs(pt.x()-last.x()),abs(pt.y()-last.y())); step=max(1,self.pen_w)
            for i in range(1,dist//step+1):
                self.erase_at(QPoint(last.x()+(pt.x()-last.x())*i*step//max(dist,1), last.y()+(pt.y()-last.y())*i*step//max(dist,1)))
            self.erase_at(pt); self._erase_last=pt; return
        if self.mode and self.start is not None:
            self.cur = self._to_img(e.position().toPoint())
            if self.mode == 'freehand':
                if not hasattr(self, 'free_pts') or self.free_pts is None: self.free_pts = [self.start]
                self.free_pts.append(self.cur)
            self.update()
        elif self._pan_from is not None:
            pos, pan0 = self._pan_from
            self.pan = pan0 + (e.position().toPoint() - pos); self._clamp_pan(); self.update()
    def mouseReleaseEvent(self, e):
        if getattr(self,'_move_from',None) is not None: self._move_from=None; return
        if getattr(self,'_move_from',None) is not None:
            pt=self._to_img(e.position().toPoint()); d=pt-self._move_from; self._move_from=pt
            ld=self.last_draw
            free=[q+d for q in ld[9]] if len(ld)>9 and ld[9] else (ld[9] if len(ld)>9 else None)
            self.last_draw=(ld[0],ld[1]+d,ld[2]+d)+ld[3:9]+(free,)+ld[10:]
            self.win.apply_style(self.pen_style); return
        if getattr(self,'_erasing',False): self._erasing=False; self._erase_last=None; return
        if self._text_drag is not None:
            self._text_drag = None; return
        if self._pan_from is not None:
            self._pan_from = None; self.win.refresh_cursor(); return
        if not (self.mode and self.start is not None and self.pix): return
        end = self._to_img(e.position().toPoint())
        if self.mode == 'crop':
            self._crop_drag = None; self._crop_move = None; self.setCursor(Qt.CursorShape.CrossCursor); return
        elif self.mode in ('line','polyline','curve','arrow','darrow','freehand','ellipse','triangle','rect','pentagon','star','balloon','heart'):
            angle = 0
            if self.mode in ('ellipse','triangle','rect','pentagon','star','balloon','heart'):
                self.cur = end; angle, ok = self.ask_angle('図形の角度', self.shape_angle)
                if not ok:  # キャンセルしたら描かない
                    self.start = None; self.cur = None; self.update(); return
                self.shape_angle = angle
            pix = QPixmap(self.pix); p = QPainter(pix)
            pen = QPen(self.pen_color, self.eff_width(), self.pen_style); pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            if angle:
                c = QRect(self.start, end).normalized().center()
                p.translate(c.x(), c.y()); p.rotate(angle); p.translate(-c.x(), -c.y())
            free_pts = None
            if self.mode == 'freehand' and getattr(self, 'free_pts', None):
                free_pts = list(self.free_pts) + [QPoint(end)]
                p.drawPolyline(QPolygon(free_pts)); self.free_pts = None
            else:
                self.draw_shape(p, self.start, end, self.head_len())
            p.end()
            self.last_draw = (QPixmap(self.pix), QPoint(self.start), QPoint(end), self.mode, angle, QColor(self.pen_color), self.pen_style, self.fill, QColor(self.fill_color), free_pts, self.wave_width, self.wave_pitch)
            self.win.set_image_pix(pix, keep_last=True); self.win.pkg.show()
        elif self.mode == 'text':
            text, ok = QInputDialog.getText(self, 'テキスト', '文字を入力')
            if ok and text:
                default_size = self.text_size or max(32, min(500, min(self.pix.width(), self.pix.height()) // 25))
                size, ok2 = QInputDialog.getInt(self, '文字の大きさ', '大きさ(px)', default_size, 8, 500)
                if not ok2:  # キャンセルしたら描かない
                    self.start = None; self.cur = None; self.update(); return
                self.text_size = size
                self.preview_text = (text, size); angle, ok3 = self.ask_angle('文字の角度', self.text_angle)
                if not ok3:
                    self.start = None; self.cur = None; self.update(); return
                self.text_angle = angle
                pix = QPixmap(self.pix); p = QPainter(pix)
                p.setPen(self.pen_color); p.setFont(QFont('Yu Gothic UI', size, QFont.Weight.Bold))
                p.translate(self.start.x(), self.start.y()); p.rotate(angle); p.drawText(0, 0, text); p.end(); self.win.set_image_pix(pix)
        self.start = None; self.cur = None; self.update()
    def confirm_text(self):
        if not self.pending_text or not self.pix: return
        text, size, angle = self.pending_text; at = self.text_pos
        pix = QPixmap(self.pix); p = QPainter(pix)
        p.setPen(self.pen_color); p.setFont(QFont('Yu Gothic UI', size, QFont.Weight.Bold))
        p.translate(at.x(), at.y()); p.rotate(angle)
        diag = self.pix.width() + self.pix.height()
        [p.drawText(0, int((i+1)*p.font().pointSize()*1.15), line) for i, line in enumerate(text.splitlines())]
        p.end(); self.pending_text = None; self.preview_text = None; self.preview_angle = None; self.mode = None
        self.win.set_image_pix(pix); self.win.refresh_cursor()
    def cancel_text(self):
        self.pending_text = None; self.preview_text = None; self.preview_angle = None
        self.text_pos = None; self._text_drag = None; self.last_draw = None; self.mode = None; self.update()
        self.win.refresh_cursor()
    def ask_angle(self, title, initial, on_change=None):
        dlg = QDialog(self); dlg.setWindowTitle(title)
        lay = QVBoxLayout(dlg)
        row = QHBoxLayout(); slider = QSlider(Qt.Orientation.Horizontal); slider.setRange(-180, 180); slider.setValue(-initial)
        spin = QSpinBox(); spin.setRange(-180, 180); spin.setValue(-initial); spin.setSuffix(' 度')
        row.addWidget(slider, 1); row.addWidget(spin); lay.addLayout(row)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        lay.addWidget(btns)
        def sync(v):
            slider.blockSignals(True); spin.blockSignals(True); slider.setValue(v); spin.setValue(v)
            slider.blockSignals(False); spin.blockSignals(False)
            self.preview_angle = -v; self.update()
            if on_change: on_change(-v)
        slider.valueChanged.connect(sync); spin.valueChanged.connect(sync)
        btns.accepted.connect(dlg.accept); btns.rejected.connect(dlg.reject)
        self.preview_angle = initial; self.update()
        ok = dlg.exec() == QDialog.DialogCode.Accepted
        val = -spin.value()
        if self.pending_text:  # フロート文字は残し、プレビュー角度だけ戻す
            self.preview_angle = self.pending_text[2]
        else:
            self.preview_angle = None; self.preview_text = None; self.mouse_img = None
        self.update()
        return val, ok
    def head_len(self):
        return max(14, min(32, 12 + self.pen_w * 2))
    @staticmethod
    def _fit_pts(r, unit):
        # 単位円上の頂点列を、ドラッグ範囲 r いっぱいに広げて返す
        xs = [u[0] for u in unit]; ys = [u[1] for u in unit]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        return [QPoint(int(r.x() + (u[0]-x0) / (x1-x0) * r.width()),
                       int(r.y() + (u[1]-y0) / (y1-y0) * r.height())) for u in unit]
    def draw_shape(self, p, a, b, head):
        r = QRect(a, b).normalized()
        if getattr(self, 'fill', False) and self.mode in ('ellipse','rect','star','balloon','triangle','pentagon','heart'):
            p.setBrush(self.fill_color)
        else:
            p.setBrush(Qt.BrushStyle.NoBrush)
        if self.mode == 'line':
            p.drawLine(a, b)
        elif self.mode in ('arrow', 'darrow'):
            p.drawLine(a, b)
            tips = [(b, a)] + ([(a, b)] if self.mode == 'darrow' else [])
            for pt, other in tips:
                ang = math.atan2(pt.y() - other.y(), pt.x() - other.x())
                for sgn in (1, -1):
                    ha = ang + math.pi + sgn * 0.65
                    p.drawLine(QPointF(pt), QPointF(pt.x() + head * math.cos(ha), pt.y() + head * math.sin(ha)))
        elif self.mode == 'ellipse':
            p.drawEllipse(r)
        elif self.mode == 'rect':
            p.drawRect(r)
        elif self.mode == 'star':
            # 星: ドラッグした範囲いっぱいに収める（範囲からはみ出さない）
            unit = []
            for i in range(10):
                rad = 1.0 if i % 2 == 0 else 0.45
                ang = -math.pi / 2 + i * math.pi / 5
                unit.append((rad * math.cos(ang), rad * math.sin(ang)))
            p.drawPolygon(QPolygon(self._fit_pts(r, unit)))
        elif self.mode in ('triangle','pentagon','heart','polyline','curve'):
            cx, cy = r.center().x(), r.center().y()
            if self.mode in ('polyline','curve'):
                dx, dy = b.x()-a.x(), b.y()-a.y(); length = max(1.0, math.hypot(dx, dy))
                nx, ny = -dy/length, dx/length
                # 幅=山頂から谷底までの全幅、ピッチ=山から次の山（谷から次の谷）までの距離。
                # 山と谷は同数で始点・終点は中心線。長さに合わせて山の数を決め、実際のピッチは指定値に最も近づける。
                half = self.wave_width / 2.0
                cycles = max(1, round(length / max(10.0, float(self.wave_pitch))))
                pts = []
                if self.mode == 'polyline':  # ジグザグ: まず山へ上がり、山と谷を交互に結ぶ
                    pts.append(QPointF(a.x(), a.y()))
                    for i in range(cycles):
                        for frac, off in ((0.25, -half), (0.75, half)):
                            t = (i + frac) / cycles
                            pts.append(QPointF(a.x()+dx*t+nx*off, a.y()+dy*t+ny*off))
                    pts.append(QPointF(b.x(), b.y()))
                else:  # 曲線: 折れ線と同じ幅・ピッチ・位相の波線（山の数が多くても潰れないよう細かく刻む）
                    steps = max(80, cycles * 40)
                    for i in range(steps + 1):
                        t = i / steps; off = -half * math.sin(t*math.pi*2*cycles)
                        pts.append(QPointF(a.x()+dx*t+nx*off, a.y()+dy*t+ny*off))
                path = QPainterPath(); path.moveTo(pts[0])
                [path.lineTo(pt) for pt in pts[1:]]
                p.drawPath(path)
            elif self.mode == 'heart':
                path = QPainterPath(); x,y,w,h = r.x(),r.y(),r.width(),r.height()
                path.moveTo(cx, y+h*0.32)
                path.cubicTo(x+w*0.05, y-h*0.05, x-w*0.05, y+h*0.55, cx, y+h)
                path.cubicTo(x+w*1.05, y+h*0.55, x+w*0.95, y-h*0.05, cx, y+h*0.32)
                p.drawPath(path)
            else:
                # 三角・五角: ドラッグした範囲いっぱいに収める（範囲からはみ出さない）
                n = 3 if self.mode=='triangle' else 5
                unit=[(math.cos(-math.pi/2+i*2*math.pi/n), math.sin(-math.pi/2+i*2*math.pi/n)) for i in range(n)]
                p.drawPolygon(QPolygon(self._fit_pts(r, unit)))
        elif self.mode == 'balloon':
            # 参照画像に寄せた柔らかい吹き出し: 大きな角丸＋小さな曲線のしっぽ（余分な線なし）
            x, y, w, total_h = float(r.x()), float(r.y()), float(r.width()), float(r.height())
            tail = min(total_h * 0.08, w * 0.12)
            h = total_h - tail
            rx = min(w * 0.22, h * 0.55); ry = min(h * 0.45, w * 0.30)
            path = QPainterPath()
            path.moveTo(x + rx, y)
            path.lineTo(x + w - rx, y)
            path.cubicTo(x + w - rx * 0.25, y, x + w, y + ry * 0.25, x + w, y + ry)
            path.lineTo(x + w, y + h - ry)
            path.cubicTo(x + w, y + h - ry * 0.25, x + w - rx * 0.25, y + h, x + w - rx, y + h)
            path.lineTo(x + w * 0.34, y + h)
            path.cubicTo(x + w * 0.335, y + h + tail * 0.35,
                         x + w * 0.315, y + total_h - tail * 0.15,
                         x + w * 0.295, y + total_h)
            path.cubicTo(x + w * 0.29, y + h + tail * 0.45,
                         x + w * 0.275, y + h + tail * 0.10,
                         x + w * 0.26, y + h)
            path.lineTo(x + rx, y + h)
            path.cubicTo(x + rx * 0.25, y + h, x, y + h - ry * 0.25, x, y + h - ry)
            path.lineTo(x, y + ry)
            path.cubicTo(x, y + ry * 0.25, x + rx * 0.25, y, x + rx, y)
            path.closeSubpath(); p.drawPath(path)
    def paintEvent(self, e):
        p = QPainter(self); p.fillRect(self.rect(), QColor('#111111'))
        if self.pm:
            ox, oy = self._origin(); p.drawPixmap(ox, oy, self.pm)
            if self.mode in ('crop','line','polyline','curve','arrow','darrow','freehand','ellipse','triangle','rect','pentagon','star','balloon','heart') and self.start is not None and self.cur is not None and self.pix:
                sx = self.pm.width()/self.pix.width(); sy = self.pm.height()/self.pix.height()
                a = QPoint(int(ox+self.start.x()*sx), int(oy+self.start.y()*sy))
                b = QPoint(int(ox+self.cur.x()*sx), int(oy+self.cur.y()*sy))
                if self.mode == 'crop':
                    p.setPen(QPen(QColor('#1953E3'), 2)); p.drawRect(QRect(a, b).normalized())
                else:
                    pen = QPen(self.pen_color, max(1, round(self.eff_width()*sx)), self.pen_style)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap); p.setPen(pen)
                    if self.preview_angle:
                        c = QRect(a, b).normalized().center()
                        p.translate(c.x(), c.y()); p.rotate(self.preview_angle); p.translate(-c.x(), -c.y())
                    if self.mode == 'freehand' and getattr(self, 'free_pts', None):
                        p.drawPolyline(QPolygon([QPoint(int(ox+pt.x()*sx), int(oy+pt.y()*sy)) for pt in self.free_pts] + [b]))
                    else:
                        self.draw_shape(p, a, b, max(8, round(self.head_len()*sx)))
            if self.preview_text and self.start is not None and self.pix:
                sx = self.pm.width()/self.pix.width(); sy = self.pm.height()/self.pix.height()
                ox, oy = self._origin()
                text, size = self.preview_text
                p.setPen(self.pen_color); p.setFont(QFont('Yu Gothic UI', max(1, round(size*sx)), QFont.Weight.Bold))
                p.translate(int(ox+self.start.x()*sx), int(oy+self.start.y()*sy)); p.rotate(self.preview_angle or 0)
                diag = int((self.pix.width() + self.pix.height()) * sx)
                [p.drawText(0, int((i+1)*p.font().pointSize()*1.15), line) for i, line in enumerate(text.splitlines())]
            if getattr(self,'erase_preview',False):
                d=max(4,round(self.pen_w*4*self.zoom)); cx,cy=self.width()//2,self.height()//2
                p.setPen(QPen(QColor('#ffffff'),2)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawEllipse(cx-d//2,cy-d//2,d,d)
                p.setPen(QPen(QColor('#000000'),1)); p.drawEllipse(cx-d//2+2,cy-d//2+2,d-4,d-4)
        p.end()

class Main(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle(f'Narra.Photo&Movie v{VERSION}'); self.resize(1100, 750)
        self.files = []; self.idx = -1; self.current = None; self.dirty = False; self.undo_stack = []
        self.canvas = Canvas(self)
        self.video = QVideoWidget(); self.video.hide()
        self.player = QMediaPlayer(); self.audio = QAudioOutput(); self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.seek = QSlider(Qt.Orientation.Horizontal); self.seek.hide()
        self.player.positionChanged.connect(lambda p: None if self.seek.isSliderDown() else self.seek.setValue(p))
        self.player.durationChanged.connect(lambda d: self.seek.setRange(0, d))
        self.seek.sliderMoved.connect(self.player.setPosition)
        central = QWidget(); lay = QVBoxLayout(central)
        lay.addWidget(self.canvas, 1); lay.addWidget(self.video, 1); lay.addWidget(self.seek)
        self.setCentralWidget(central)
        tb = QToolBar(); self.addToolBar(tb); tb.setMovable(False); tb.setIconSize(QSize(30,30)); tb.setStyleSheet('QToolButton{padding:6px 8px}')
        icon_color = self.palette().color(QPalette.ColorRole.WindowText)
        from PyQt6.QtWidgets import QToolButton, QMenu
        file_btn = QToolButton(); file_btn.setIcon(toolbar_icon('file', icon_color)); file_btn.setIconSize(QSize(30,30)); file_btn.setToolTip('ファイル'); file_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        fm = QMenu(file_btn); fm.setStyleSheet('QMenu{font-size:16px} QMenu::item{padding:8px 28px}')
        for label, fn in [('開く', self.open_file), ('貼り付け', self.paste_clipboard), ('保存', self.save), ('名前を付けて保存', self.save_as)]:
            act = fm.addAction(label); act.triggered.connect(fn)
        file_btn.setMenu(fm); tb.addWidget(file_btn)
        for kind, tip, fn in [('prev','前の画像',lambda: self.move(-1)), ('next','次の画像',lambda: self.move(1)), ('undo','戻す',self.undo),
                          ('rotate','回転',self.rotate), ('crop','切り取り',self.start_crop), ('copy','コピー',self.copy_image), ('trash','削除',self.delete_file)]:
            a = QAction(toolbar_icon(kind, icon_color), '', self); a.setToolTip(tip); a.triggered.connect(fn); tb.addAction(a)
        # 右側の操作パネル（別窓にもできる）
        tabs = QTabWidget()
        def panel(items):
            w = QWidget(); lay = QVBoxLayout(w)
            for label, fn in items:
                b = QPushButton(label); b.clicked.connect(fn); lay.addWidget(b)
            lay.addStretch(1); return w
        # 階層表示: タブ「描画」の下は線／図形／塗りつぶしだけを最初に見せ、
        # グループ名をクリックした時だけ、その下の階層を開く（平置きにしない）。
        self._menu_btns = []
        draw_w = QWidget(); dl = QBoxLayout(QBoxLayout.Direction.TopToBottom, draw_w); dl.setContentsMargins(4,2,4,2)
        def group(name, items):
            box = QWidget(); bl = QVBoxLayout(box); bl.setContentsMargins(2,2,2,2)
            head = QPushButton('▶ '+name); head.setStyleSheet('text-align:left;font-weight:bold')
            body = QWidget(); yl = QVBoxLayout(body); yl.setContentsMargins(12,0,0,0)
            for label, fn in items:
                b = QPushButton(label); b.setStyleSheet('text-align:left;border:none'); b.clicked.connect(fn); yl.addWidget(b)
                self._menu_btns.append((label,b))
            body.hide()
            head.clicked.connect(lambda: (body.setVisible(not body.isVisible()), head.setText(('▼ ' if body.isVisible() else '▶ ')+name)))
            bl.addWidget(head); bl.addWidget(body); bl.addStretch(1); dl.addWidget(box)
        group('線', [('╱ 直線',lambda:self.set_mode('line')),('⋀⋁ 折れ線',lambda:self.set_mode('polyline')),('〜 曲線',lambda:self.set_mode('curve')),('↗ 片矢印',lambda:self.set_mode('arrow')),('↔ 両矢印',lambda:self.set_mode('darrow')),('✎ フリーハンド',lambda:self.set_mode('freehand'))])
        group('図形', [('円',lambda:self.set_mode('ellipse')),('三角',lambda:self.set_mode('triangle')),('四角',lambda:self.set_mode('rect')),('五角',lambda:self.set_mode('pentagon')),('星',lambda:self.set_mode('star')),('吹き出し',lambda:self.set_mode('balloon')),('ハート',lambda:self.set_mode('heart'))])
        group('塗りつぶし', [('塗りつぶし',lambda:self.set_mode('fill'))])
        group('文字', [('文字入力',lambda:self.set_mode('text'))])
        group('消去', [('パーツ',lambda:self.set_mode('erase_part')),('全パーツ',lambda:self.erase_all()),('修正ペン',lambda:self.set_mode('erase_pen'))])
        self._shape_btns = {}
        for label,b in self._menu_btns:
            if label in ('円','三角','四角','五角','星','吹き出し','ハート'):
                self._shape_btns[label] = b
                b.setIcon(self.shape_icon(label, self.palette().color(QPalette.ColorRole.WindowText))); b.setIconSize(QSize(18,18))
        self._shape_icon_sel = ''
        dl.addStretch(1)
        tabs.addTab(draw_w, '描画')
        tabs.addTab(panel([('再生/停止', self.toggle_play), ('動画カット', self.cut_video)]), '動画')
        dock = QDockWidget('操作パネル', self); dock.setWidget(tabs)
        dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable | QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas); self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        tabs.setMaximumWidth(190)
        def on_dock(area):
            horiz = area in (Qt.DockWidgetArea.TopDockWidgetArea, Qt.DockWidgetArea.BottomDockWidgetArea)
            dl.setDirection(QBoxLayout.Direction.LeftToRight if horiz else QBoxLayout.Direction.TopToBottom)
            tabs.setMaximumWidth(16777215 if horiz else 190)
        dock.dockLocationChanged.connect(on_dock)
        dock.setStyleSheet('QDockWidget{font-size:16px}')
        title_w = QWidget(); tl = QHBoxLayout(title_w); tl.setContentsMargins(6,2,2,2)
        tl.addWidget(QLabel('操作パネル')); tl.addStretch(1)
        float_btn = QPushButton(); float_btn.setIcon(toolbar_icon('detach', icon_color)); float_btn.setIconSize(QSize(24,24)); float_btn.setFixedSize(30,30)
        float_btn.clicked.connect(lambda: dock.setFloating(not dock.isFloating())); tl.addWidget(float_btn)
        dock.setTitleBarWidget(title_w)
        zoom_w = QWidget(); zl = QHBoxLayout(zoom_w); zl.setContentsMargins(4, 0, 4, 0); zl.setSpacing(2)
        self.zoom_spin = QSpinBox(); self.zoom_spin.setRange(1, 9999); self.zoom_spin.setSingleStep(25); self.zoom_spin.setValue(100); self.zoom_spin.setSuffix('%'); self.zoom_spin.setKeyboardTracking(False)
        self.zoom_spin.valueChanged.connect(lambda v: self.set_zoom_abs(v/100))
        fit_btn = QPushButton('全体表示'); fit_btn.clicked.connect(lambda: self.set_zoom(0)); zl.addWidget(fit_btn); zl.addWidget(self.zoom_spin)
        self.statusBar().addPermanentWidget(zoom_w)
        pkg = QWidget(self, Qt.WindowType.Tool); pkg.setWindowTitle('描画設定')
        pl = QVBoxLayout(pkg)
        self.pkg_style = QPushButton('線種'); self.pkg_style.clicked.connect(self.pick_style)
        self.pkg_width = QPushButton('太さ'); self.pkg_width.clicked.connect(self.pick_width)
        self.pkg_color = QPushButton('色'); self.pkg_color.clicked.connect(self.pick_color)
        self.pkg_angle = QPushButton('角度'); self.pkg_angle.clicked.connect(self.pick_pkg_angle)
        self.pkg_alpha = QPushButton('透過率'); self.pkg_alpha.clicked.connect(self.pick_alpha)
        self.pkg_wave = QPushButton('幅・ピッチ'); self.pkg_wave.clicked.connect(self.pick_wave)
        for b in (self.pkg_style, self.pkg_width, self.pkg_color, self.pkg_angle, self.pkg_alpha, self.pkg_wave): pl.addWidget(b)
        move_btn = QPushButton('移動'); move_btn.clicked.connect(lambda: setattr(self.canvas,'move_mode',True) or self.statusBar().showMessage('ドラッグで移動できます')); pl.addWidget(move_btn)
        self.pkg_ok = QPushButton('OK'); self.pkg_ok.setStyleSheet('background:#1953E3;color:white;font-weight:bold;padding:8px;border-radius:6px')
        self.pkg_ok.clicked.connect(self.pkg_confirm); pl.addWidget(self.pkg_ok)
        close_btn = QPushButton('閉じる'); close_btn.clicked.connect(lambda: self.pkg.hide()); pl.addWidget(close_btn)
        self.pkg = pkg
        self.setAcceptDrops(True)
        self.statusBar().showMessage('ファイルを開いてください（ドラッグ＆ドロップもできます）')
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls(): e.acceptProposedAction()
    def dropEvent(self, e):
        for u in e.mimeData().urls():
            path = Path(u.toLocalFile())
            if path.suffix.lower() in IMG | VID | {'.lnk'}:
                self.load(path); break
    def confirm_discard(self):
        if not self.dirty: return True
        r = QMessageBox.question(self, '未保存の編集', '編集が保存されていません。破棄して移動しますか？')
        return r == QMessageBox.StandardButton.Yes
    def shape_icon(self, label, color):
        # 図形アイコンは全部同じ線画・同じ太さで描く。色は呼び出し側が決める
        # （通常はテーマの文字色、選択中は水色ハイライトの上で読める黒）。
        pm=QPixmap(36,36); pm.fill(Qt.GlobalColor.transparent); pp=QPainter(pm); pp.setRenderHint(QPainter.RenderHint.Antialiasing)
        pp.setPen(QPen(color,2.5)); pp.setBrush(Qt.BrushStyle.NoBrush)
        if label=='円': pp.drawEllipse(6,6,24,24)
        elif label=='三角': pp.drawPolygon(QPolygon([QPoint(18,5),QPoint(32,30),QPoint(4,30)]))
        elif label=='四角': pp.drawRect(6,6,24,24)
        elif label=='五角': pp.drawPolygon(QPolygon([QPoint(int(18+14*math.cos(-math.pi/2+i*2*math.pi/5)),int(18+14*math.sin(-math.pi/2+i*2*math.pi/5))) for i in range(5)]))
        elif label=='星': pp.drawPolygon(QPolygon([QPoint(int(18+(15 if i%2==0 else 6)*math.cos(-math.pi/2+i*math.pi/5)),int(18+(15 if i%2==0 else 6)*math.sin(-math.pi/2+i*math.pi/5))) for i in range(10)]))
        elif label=='吹き出し': pp.drawEllipse(4,6,28,20); pp.drawLine(12,25,9,33); pp.drawLine(9,33,19,26)
        elif label=='ハート':
            path=QPainterPath(); path.moveTo(18,31); path.cubicTo(4,20,5,6,12,6); path.cubicTo(16,6,18,10,18,13); path.cubicTo(18,10,20,6,24,6); path.cubicTo(31,6,32,20,18,31); pp.drawPath(path)
        pp.end(); return QIcon(pm)
    def refresh_cursor(self):
        c = self.canvas
        labels={'line':'直線','polyline':'折れ線','curve':'曲線','arrow':'片矢印','darrow':'両矢印','freehand':'フリーハンド','ellipse':'円','triangle':'三角','rect':'四角','pentagon':'五角','star':'星','balloon':'吹き出し','heart':'ハート','fill':'塗りつぶし','text':'文字入力','erase_part':'パーツ','erase_pen':'修正ペン'}
        for label,b in getattr(self,'_menu_btns',[]):
            sel = labels.get(c.mode) and label.endswith(labels[c.mode]) and not (c.mode=='erase_part' and label=='全パーツ')
            b.setStyleSheet('text-align:left;border:none;background:#add8e6;color:#000' if sel else 'text-align:left;border:none')
        # 選択中の図形アイコンだけ黒に描き直す（白い線画は水色ハイライトに埋もれる）。
        sel_shape = labels.get(c.mode) if labels.get(c.mode) in getattr(self,'_shape_btns',{}) else None
        if sel_shape != getattr(self,'_shape_icon_sel',''):
            self._shape_icon_sel = sel_shape
            for label,b in getattr(self,'_shape_btns',{}).items():
                b.setIcon(self.shape_icon(label, QColor('#000000') if label==sel_shape else self.palette().color(QPalette.ColorRole.WindowText)))
        if c.mode == 'erase_pen':
            d=max(4,min(1024,round(c.pen_w*4*c.zoom))); pm=QPixmap(d+2,d+2); pm.fill(Qt.GlobalColor.transparent)
            pp=QPainter(pm); pp.setPen(QPen(QColor('#000000'),2)); pp.drawEllipse(1,1,d,d); pp.setPen(QPen(QColor('#ffffff'),1)); pp.drawEllipse(2,2,d-2,d-2); pp.end()
            from PyQt6.QtGui import QCursor; c.setCursor(QCursor(pm))
        else:
            c.setCursor(Qt.CursorShape.CrossCursor if c.mode else
                        Qt.CursorShape.OpenHandCursor if c.can_pan() else Qt.CursorShape.ArrowCursor)
    def start_crop(self):
        if self.canvas.pending_text:
            self.set_mode('crop'); return
        if self.canvas.pix:
            item, ok = QInputDialog.getItem(self, '切り取り', 'アスペクト比', ['フリー', '1:1', '4:3', '16:9'], 0, False)
            if not ok: return
            self.canvas.crop_aspect = {'フリー': None, '1:1': 1.0, '4:3': 4/3, '16:9': 16/9}[item]
            self.canvas.mode = 'crop'; self.refresh_cursor(); self.canvas.crop_rect = self.canvas.crop_initial()
            self.canvas.start = self.canvas.crop_rect.topLeft(); self.canvas.cur = self.canvas.crop_rect.bottomRight()
            self.canvas.update(); self.statusBar().showMessage('辺をドラッグして絞り、内側をドラッグして移動、ダブルクリックで切り取り確定')
    def set_mode(self, m):
        if self.canvas.pending_text:
            self.statusBar().showMessage('文字を確定するか、調整画面の「やめる」を押してください')
            if getattr(self, '_text_ctl', None): self._text_ctl.raise_(); self._text_ctl.activateWindow()
            return
        if m == 'text' and not self.canvas.pix:
            self.statusBar().showMessage('先に画像を開いてください'); return
        if m == 'text' and self.canvas.mode != 'text':
            dlg = QDialog(self); dlg.setWindowTitle('文字を作成')
            lay = QVBoxLayout(dlg); edit = QPlainTextEdit(); edit.setPlaceholderText('文字を入力（複数行可）')
            lay.addWidget(edit)
            size_spin = type('S',(),{'value':lambda self: self._v})(); size_spin._v = self.canvas.text_size or 48
            angle_spin = type('S',(),{'value':lambda self: self._v})(); angle_spin._v = self.canvas.text_angle
            btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            btns.accepted.connect(dlg.accept); btns.rejected.connect(dlg.reject); lay.addWidget(btns)
            if dlg.exec() != QDialog.DialogCode.Accepted or not edit.toPlainText().strip():
                return
            self.canvas.text_size = size_spin.value(); self.canvas.text_angle = angle_spin.value()
            self.canvas.pending_text = (edit.toPlainText(), size_spin.value(), angle_spin.value())
            self.canvas.preview_text = (edit.toPlainText(), size_spin.value())
            self.canvas.preview_angle = angle_spin.value()
            self.canvas.mode = 'text'; self.refresh_cursor()
            c = self.canvas
            c.text_pos = QPoint(c.pix.width()//3, c.pix.height()//3) if c.pix else QPoint(100, 100)
            c.start = c.text_pos; c.update()
            if getattr(self, '_text_ctl', None) and self._text_ctl.isVisible():
                self._text_ctl.raise_(); return
            ctl = QDialog(self); ctl.setWindowTitle('文字の調整'); ctl.setModal(False)
            cl = QVBoxLayout(ctl)
            for label, lo, hi, val, suffix, fn in [
                ('大きさ', 8, 500, c.text_size, ' px', lambda v: self._float_text(size=v)),
                ('角度', -180, 180, -c.text_angle, ' 度', lambda v: self._float_text(angle=-v))]:
                row = QHBoxLayout(); sl = QSlider(Qt.Orientation.Horizontal); sl.setRange(lo, hi); sl.setValue(val)
                sp = QSpinBox(); sp.setRange(lo, hi); sp.setValue(val); sp.setSuffix(suffix)
                sl.valueChanged.connect(sp.setValue); sp.valueChanged.connect(sl.setValue); sp.valueChanged.connect(fn)
                row.addWidget(_QL(label)); row.addWidget(sl, 1); row.addWidget(sp); cl.addLayout(row)
            color_btn = QPushButton('色'); color_btn.clicked.connect(lambda: (self.pick_color(), c.update())); cl.addWidget(color_btn)
            new_btn = QPushButton('新規作成'); new_btn.clicked.connect(lambda: (c.confirm_text(), QTimer.singleShot(0, lambda: self.set_mode('text')))); cl.addWidget(new_btn)
            btn_row = QHBoxLayout()
            ok_btn = QPushButton('この位置で確定'); ok_btn.clicked.connect(lambda: c.confirm_text())
            ng_btn = QPushButton('やめる'); ng_btn.clicked.connect(ctl.reject)
            btn_row.addWidget(ok_btn); btn_row.addWidget(ng_btn); cl.addLayout(btn_row)
            ctl.rejected.connect(c.cancel_text)
            ctl.show(); self._text_ctl = ctl
            self.statusBar().showMessage('ドラッグで移動し、大きさ・角度を調整して確定してください')
            return
        self.canvas.mode = None if self.canvas.mode == m else m
        self.refresh_cursor()
        names = {'line':'直線','polyline':'折れ線','curve':'曲線','arrow':'片矢印','darrow':'両矢印','freehand':'フリーハンド','ellipse':'円','triangle':'三角','rect':'四角','pentagon':'五角','star':'星','balloon':'吹き出し','heart':'ハート','fill':'塗りつぶし','crop':'切り取り','text':'文字','erase_part':'パーツ','erase_pen':'修正ペン'}
        self.statusBar().showMessage(f'モード: {names.get(self.canvas.mode, "なし")}')
        if hasattr(self, 'pkg'):
            is_fill = self.canvas.mode == 'fill'
            self.pkg_angle.setEnabled(not is_fill); self.pkg_alpha.setEnabled(is_fill); self.pkg_wave.setEnabled(self.canvas.mode in ('polyline','curve'))
            if self.canvas.mode: self.pkg.show()  # 閉じるのは「閉じる」ボタンか×だけ
    def pkg_confirm(self):
        self.canvas.last_draw=None; self.canvas.last_fill=None; self.canvas.move_mode=False
        self.statusBar().showMessage('確定しました')
    def pick_pkg_angle(self):
        c = self.canvas; ld = c.last_draw
        can = bool(ld and c.pix and ld[0].size() == c.pix.size()
                    )
        orig_pix = QPixmap(c.pix) if can else None; orig_dirty = self.dirty
        def redraw(angle):
            if not can: return
            base, a, b, mode, _old, color, style, was_fill, was_fc = ld[:9]
            pix = QPixmap(base); p = QPainter(pix)
            pen = QPen(color, c.eff_width(), style); pen.setCapStyle(Qt.PenCapStyle.RoundCap); p.setPen(pen)
            if angle:
                ctr = a if mode in ('line','polyline','curve','arrow','darrow','freehand') else QRect(a, b).normalized().center(); p.translate(ctr.x(), ctr.y()); p.rotate(angle); p.translate(-ctr.x(), -ctr.y())
            if mode == 'freehand' and len(ld) > 9 and ld[9]:
                p.drawPolyline(QPolygon(ld[9]))
            else:
                old_mode, old_fill, old_fc = c.mode, c.fill, c.fill_color
                old_wave = (c.wave_width, c.wave_pitch)
                if len(ld) > 11: c.wave_width, c.wave_pitch = ld[10], ld[11]
                c.mode = mode; c.fill = was_fill; c.fill_color = was_fc; c.draw_shape(p, a, b, c.head_len())
                c.mode = old_mode; c.fill = old_fill; c.fill_color = old_fc; c.wave_width, c.wave_pitch = old_wave
            p.end()
            c.set_pix(pix); self.dirty = True
        val, ok = c.ask_angle('角度', ld[4] if can else c.shape_angle, on_change=redraw)
        if ok:
            if can and ld[3] in ('ellipse','triangle','rect','pentagon','star','balloon','heart'): c.shape_angle = val
            elif not can: c.shape_angle = val
            if can:
                c.last_draw = ld[:4] + (val,) + ld[5:]; redraw(val)
        elif can:
            c.set_pix(orig_pix); self.dirty = orig_dirty
    def _float_text(self, size=None, angle=None):
        c = self.canvas
        if not c.pending_text: return
        text, s0, a0 = c.pending_text
        if size is not None: s0 = size; c.text_size = size
        if angle is not None: a0 = angle; c.text_angle = angle
        c.pending_text = (text, s0, a0); c.preview_text = (text, s0); c.preview_angle = a0; c.update()
    def pick_style(self):
        from PyQt6.QtGui import QIcon
        styles = [Qt.PenStyle.SolidLine, Qt.PenStyle.DashLine, Qt.PenStyle.DotLine, Qt.PenStyle.DashDotLine]
        dlg = QDialog(self); dlg.setWindowTitle('線種'); lay = QVBoxLayout(dlg)
        for st in styles:
            pix = QPixmap(220, 24); pix.fill(QColor(0,0,0,0)); pp = QPainter(pix)
            pen = QPen(self.canvas.pen_color, 3, st); pen.setCapStyle(Qt.PenCapStyle.RoundCap); pp.setPen(pen)
            pp.drawLine(5, 12, 215, 12); pp.end()
            btn = QPushButton(); btn.setIcon(QIcon(pix)); btn.setIconSize(pix.size()); btn.setMinimumHeight(36)
            if st == self.canvas.pen_style: btn.setStyleSheet('border:2px solid #1953E3')
            btn.clicked.connect(lambda _=False, s=st: (self.apply_style(s), dlg.accept()))
            lay.addWidget(btn)
        dlg.exec()
    def apply_style(self, style):
        # 線種は太さ・幅ピッチと同じく、直前に描いたものにもその場で反映する
        c = self.canvas; c.pen_style = style
        if not (c.last_draw and c.pix and c.last_draw[0].size() == c.pix.size()):
            return
        base, a, b, mode, angle, color, _old, was_fill, was_fill_color = c.last_draw[:9]
        pix = QPixmap(base); p = QPainter(pix)
        pen = QPen(color, c.eff_width(), style); pen.setCapStyle(Qt.PenCapStyle.RoundCap); p.setPen(pen)
        if angle:
            ctr = a if mode in ('line','polyline','curve','arrow','darrow','freehand') else QRect(a, b).normalized().center(); p.translate(ctr.x(), ctr.y()); p.rotate(angle); p.translate(-ctr.x(), -ctr.y())
        if mode == 'freehand' and len(c.last_draw) > 9 and c.last_draw[9]:
            p.drawPolyline(QPolygon(c.last_draw[9]))
        else:
            old_mode, old_fill, old_fc = c.mode, c.fill, c.fill_color
            old_wave = (c.wave_width, c.wave_pitch)
            if len(c.last_draw) > 11: c.wave_width, c.wave_pitch = c.last_draw[10], c.last_draw[11]
            c.mode = mode; c.fill = was_fill; c.fill_color = was_fill_color; c.draw_shape(p, a, b, c.head_len())
            c.mode = old_mode; c.fill = old_fill; c.fill_color = old_fc; c.wave_width, c.wave_pitch = old_wave
        p.end()
        c.last_draw = c.last_draw[:6] + (style,) + c.last_draw[7:]
        c.set_pix(pix); self.dirty = True
    def pick_width(self):
        dlg = QDialog(self); dlg.setWindowTitle('線の太さ')
        lay = QVBoxLayout(dlg); row = QHBoxLayout()
        slider = QSlider(Qt.Orientation.Horizontal); slider.setRange(1, 50); slider.setValue(self.canvas.pen_w)
        spin = QSpinBox(); spin.setRange(1, 50); spin.setValue(self.canvas.pen_w); spin.setSuffix(' px')
        row.addWidget(slider, 1); row.addWidget(spin); lay.addLayout(row)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        lay.addWidget(btns); btns.accepted.connect(dlg.accept); btns.rejected.connect(dlg.reject)
        orig_w = self.canvas.pen_w; orig_dirty = self.dirty
        self.canvas.erase_preview = self.canvas.mode=='erase_pen'; self.canvas.update()
        if self.canvas.erase_preview:
            # 盤面中央の丸がダイアログに隠れないよう、左上へ寄せる
            QTimer.singleShot(0, lambda: dlg.move(self.x()+40, self.y()+80))
        def apply_w(v):
            self.canvas.pen_w = v; self.refresh_cursor()
            if self.canvas.mode in ('erase_pen','erase_part'): self.canvas.update(); return
            c = self.canvas
            if c.last_draw and c.pix and c.last_draw[0].size() == c.pix.size():
                base, a, b, mode, angle, color, style, was_fill, was_fill_color = c.last_draw[:9]
                pix = QPixmap(base); p = QPainter(pix)
                pen = QPen(color, c.eff_width(), style); pen.setCapStyle(Qt.PenCapStyle.RoundCap); p.setPen(pen)
                if angle:
                    ctr = a if mode in ('line','polyline','curve','arrow','darrow','freehand') else QRect(a, b).normalized().center(); p.translate(ctr.x(), ctr.y()); p.rotate(angle); p.translate(-ctr.x(), -ctr.y())
                if mode == 'freehand' and len(c.last_draw) > 9 and c.last_draw[9]:
                    p.drawPolyline(QPolygon(c.last_draw[9]))
                else:
                    old_mode, old_fill, old_fc = c.mode, c.fill, c.fill_color
                    old_wave = (c.wave_width, c.wave_pitch)
                    if len(c.last_draw) > 11: c.wave_width, c.wave_pitch = c.last_draw[10], c.last_draw[11]
                    c.mode = mode; c.fill = was_fill; c.fill_color = was_fill_color; c.draw_shape(p, a, b, c.head_len())
                    c.mode = old_mode; c.fill = old_fill; c.fill_color = old_fc; c.wave_width, c.wave_pitch = old_wave
                p.end()
                c.set_pix(pix); self.dirty = True
        slider.valueChanged.connect(spin.setValue); spin.valueChanged.connect(slider.setValue); spin.valueChanged.connect(apply_w)
        accepted = dlg.exec() == QDialog.DialogCode.Accepted
        self.canvas.erase_preview=False; self.canvas.update()
        if not accepted:
            apply_w(orig_w); self.dirty = orig_dirty
    def fit_zoom(self):
        c = self.canvas
        if c.pix and c.width() > 0:
            c.zoom = min(c.width()/c.pix.width(), c.height()/c.pix.height(), 1.0)
            c.pan = QPoint(0, 0); c.update_view(); self.refresh_cursor()
    def _zoom_cap(self):
        c = self.canvas
        if not c.pix: return 99.0
        w, h = c.pix.width(), c.pix.height()
        return max(0.01, min(99.0, 12000 / max(w, h), (64_000_000 / (w * h)) ** 0.5))
    def set_zoom_abs(self, z):
        self.canvas.zoom = max(0.01, min(self._zoom_cap(), z))
        self.canvas.update_view(); self.refresh_cursor()
    def set_zoom(self, f):
        if f == 0:
            self.fit_zoom(); self.refresh_cursor(); return
        self.canvas.zoom = max(0.01, min(self._zoom_cap(), self.canvas.zoom * f))
        self.canvas.update_view(); self.refresh_cursor()  # 拡大率表示はupdate_viewが実表示率に合わせる
    def pick_wave(self):
        # 幅（山頂〜谷底の全幅）とピッチ（山〜次の山の距離）。直前に描いた折れ線・曲線はスライダーでその場で変わる
        c = self.canvas
        dlg = QDialog(self); dlg.setWindowTitle('折れ線・曲線の幅とピッチ'); lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel('幅（山頂から谷底まで）／ピッチ（山から次の山まで）。描いた直後なら実際の線がその場で変わります'))
        rows = {}
        for key, label, lo, hi, val in [('width', '幅', 10, 600, c.wave_width), ('pitch', 'ピッチ', 20, 500, c.wave_pitch)]:
            row = QHBoxLayout(); sl = QSlider(Qt.Orientation.Horizontal); sl.setRange(lo, hi); sl.setValue(val)
            sp = QSpinBox(); sp.setRange(lo, hi); sp.setValue(val); sp.setSuffix(' px')
            row.addWidget(QLabel(label)); row.addWidget(sl, 1); row.addWidget(sp); lay.addLayout(row)
            rows[key] = (sl, sp)
        orig = (c.wave_width, c.wave_pitch); orig_dirty = self.dirty
        orig_pix = QPixmap(c.pix) if c.pix else None; orig_last = c.last_draw
        def redraw():
            if not (c.last_draw and c.pix and c.last_draw[3] in ('polyline','curve')):
                return
            base, a, b, mode, angle, color, style, was_fill, was_fc = c.last_draw[:9]
            pix = QPixmap(base); p = QPainter(pix)
            pen = QPen(color, c.eff_width(), style); pen.setCapStyle(Qt.PenCapStyle.RoundCap); p.setPen(pen)
            if angle: p.translate(a.x(), a.y()); p.rotate(angle); p.translate(-a.x(), -a.y())
            old_mode = c.mode; c.mode = mode; c.draw_shape(p, a, b, c.head_len()); c.mode = old_mode; p.end()
            c.set_pix(pix); c.update(); self.dirty = True
            c.last_draw = tuple(c.last_draw[:10]) + (c.wave_width, c.wave_pitch)
        def apply_wave():
            c.wave_width = rows['width'][1].value(); c.wave_pitch = rows['pitch'][1].value(); redraw()
        for sl, sp in rows.values():
            sl.valueChanged.connect(sp.setValue); sp.valueChanged.connect(sl.setValue); sp.valueChanged.connect(lambda _v: apply_wave())
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject); lay.addWidget(bb)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            c.wave_width, c.wave_pitch = orig
            if orig_pix is not None and c.last_draw and c.last_draw[3] in ('polyline','curve'):
                c.set_pix(orig_pix); c.last_draw = orig_last; self.dirty = orig_dirty
    def pick_alpha(self):
        # スライダーを動かすと、直前に描いた図形の塗りにもその場で反映する（太さ調整と同じ要領）
        dlg = QDialog(self); dlg.setWindowTitle('透過率')
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel('透過率（0%=しっかり塗る 〜 100%=透明）。塗った直後なら、スライダーで実際の塗った部分が変わります'))
        row = QHBoxLayout(); slider = QSlider(Qt.Orientation.Horizontal); slider.setRange(0, 100)
        spin = QSpinBox(); spin.setRange(0, 100); spin.setSuffix(' %')
        orig_alpha = self.canvas.fill_color.alpha(); orig_dirty = self.dirty
        orig_v = 100 - round(orig_alpha/255*100)
        slider.setValue(orig_v); spin.setValue(orig_v)
        row.addWidget(slider, 1); row.addWidget(spin); lay.addLayout(row)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        lay.addWidget(btns); btns.accepted.connect(dlg.accept); btns.rejected.connect(dlg.reject)
        orig_last = self.canvas.last_draw; orig_fill = self.canvas.last_fill
        orig_pix = QPixmap(self.canvas.pix) if self.canvas.pix else None
        def redraw_last(was_fill, fc):
            c = self.canvas
            if not (c.last_draw and c.pix and c.last_draw[0].size() == c.pix.size() and c.last_draw[3] in ('ellipse','rect','star','balloon','triangle','pentagon','heart')):
                return
            base, a, b, mode, angle, color, style, _wf, _wfc = c.last_draw[:9]
            c.last_draw = (base, a, b, mode, angle, color, style, was_fill, QColor(fc)) + tuple(c.last_draw[9:])
            pix = QPixmap(base); p = QPainter(pix)
            pen = QPen(color, c.eff_width(), style); pen.setCapStyle(Qt.PenCapStyle.RoundCap); p.setPen(pen)
            if angle:
                ctr = a if mode in ('line','polyline','curve','arrow','darrow','freehand') else QRect(a, b).normalized().center(); p.translate(ctr.x(), ctr.y()); p.rotate(angle); p.translate(-ctr.x(), -ctr.y())
            old_mode, old_fill, old_fc = c.mode, c.fill, c.fill_color
            c.mode = mode; c.fill = was_fill; c.fill_color = QColor(fc); c.draw_shape(p, a, b, c.head_len())
            c.mode = old_mode; c.fill = old_fill; c.fill_color = old_fc; p.end()
            c.set_pix(pix)
        def apply_v(v):
            c = self.canvas
            fc = QColor(c.fill_color); fc.setAlpha(255 if v == 0 else round(255*(100-v)/100)); c.fill_color = fc
            if c.last_fill and c.pix and c.last_fill[0].size() == c.pix.size():
                base, runs, col = c.last_fill; col = QColor(col); col.setAlpha(fc.alpha())
                img = base.toImage().convertToFormat(QImage.Format.Format_ARGB32)
                ptr = img.bits(); ptr.setsize(img.sizeInBytes()); data = memoryview(ptr)
                buf = bytearray(data); _blend_runs(buf, img.bytesPerLine(), runs, col); data[:] = buf
                c.last_fill = (base, runs, col); c.set_pix(QPixmap.fromImage(img)); self.dirty = True
            elif c.last_draw and c.last_draw[7]:
                # 塗りつぶしでなく、塗った図形（ハート等）の直後なら、その図形を
                # 新しい透過率で描き直して、スライダーの効果をその場で見せる
                redraw_last(True, fc); self.dirty = True
            c.update()
        slider.valueChanged.connect(spin.setValue); spin.valueChanged.connect(slider.setValue); spin.valueChanged.connect(apply_v)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.statusBar().showMessage(f'透過率を{spin.value()}%にしました（0%=しっかり塗る）')
        else:
            fc = QColor(self.canvas.fill_color); fc.setAlpha(orig_alpha); self.canvas.fill_color = fc
            self.canvas.last_fill = orig_fill  # キャンセルしたら塗った部分も元に戻す
            if orig_pix is not None: self.canvas.set_pix(orig_pix)
            if orig_last and orig_last[3] in ('ellipse','rect','star','balloon','triangle','pentagon','heart'):
                self.canvas.last_draw = orig_last
                redraw_last(orig_last[7], orig_last[8])
            self.dirty = orig_dirty; self.canvas.update()
    def pick_line(self):
        items = ['線', '片矢印', '両矢印']; modes = ['line', 'arrow', 'darrow']
        v, ok = QInputDialog.getItem(self, '線', '種類を選んでください', items, 0, False)
        if ok: self.set_mode(modes[items.index(v)])
    def pick_shape(self):
        items = ['円', '四角', '星', '吹き出し']; modes = ['ellipse', 'rect', 'star', 'balloon']
        v, ok = QInputDialog.getItem(self, '図形', '種類を選んでください', items, 0, False)
        if ok: self.set_mode(modes[items.index(v)])
    def pick_color(self):
        c = QColorDialog.getColor(self.canvas.pen_color, self)
        if c.isValid():
            cv = self.canvas; cv.pen_color = c
            fc = QColor(c); fc.setAlpha(255); cv.fill_color = fc
            ld = cv.last_draw
            if ld:
                # 塗った図形は中身も新しい色に（透過率はそのまま）
                new_fc = QColor(c); new_fc.setAlpha(ld[8].alpha())
                cv.last_draw = ld[:5] + (QColor(c), ld[6], ld[7], new_fc) + tuple(ld[9:])
                if ld[7]: cv.fill_color = QColor(new_fc)
                self.apply_style(cv.pen_style)
            elif cv.last_fill and cv.pix and cv.last_fill[0].size() == cv.pix.size():
                # 塗りつぶした直後なら、その塗った部分も新しい色に（透過率はそのまま）
                base, runs, col = cv.last_fill; col = QColor(c); col.setAlpha(cv.last_fill[2].alpha())
                img = base.toImage().convertToFormat(QImage.Format.Format_ARGB32)
                ptr = img.bits(); ptr.setsize(img.sizeInBytes()); data = memoryview(ptr)
                buf = bytearray(data); _blend_runs(buf, img.bytesPerLine(), runs, col); data[:] = buf
                cv.last_fill = (base, runs, col); cv.fill_color = QColor(col)
                cv.set_pix(QPixmap.fromImage(img)); self.dirty = True
    def open_file(self):
        filt = '画像・動画 (' + ' '.join('*' + e for e in sorted(IMG | VID)) + ');;すべてのファイル (*.*)'
        path, _ = QFileDialog.getOpenFileName(self, '開く', '', filt)
        if path: self.load(Path(path))
    def load(self, path):
        if path.suffix.lower() == '.lnk':  # ショートカットは実体を解決
            target = QFileInfo(str(path)).symLinkTarget()
            if target: path = Path(target)
        if not self.confirm_discard(): return
        folder = path.parent
        self.files = sorted([p for p in folder.iterdir() if p.suffix.lower() in IMG|VID])
        self.idx = self.files.index(path) if path in self.files else -1
        self.show_file(path)
    def show_file(self, path):
        if self.canvas.pending_text:
            self.canvas.cancel_text()
            if getattr(self, '_text_ctl', None): self._text_ctl.accept()
        self.current = path; self.dirty = False; self.setWindowTitle(f'Narra.Photo&Movie v{VERSION} - {path.name}')
        if path.suffix.lower() in VID:
            self.canvas.hide(); self.video.show(); self.seek.show()
            self.player.setSource(QUrl.fromLocalFile(str(path))); self.player.play()
        else:
            self.player.stop(); self.video.hide(); self.seek.hide(); self.canvas.show()
            reader = QImageReader(str(path)); reader.setAutoTransform(True)
            pix = QPixmap.fromImage(reader.read())
            if pix.isNull():
                try:
                    if path.suffix.lower() in RAW:
                        import rawpy
                        with rawpy.imread(str(path)) as raw:
                            rgb = raw.postprocess(use_camera_wb=True)
                        qimg = QImage(rgb.tobytes(), rgb.shape[1], rgb.shape[0], rgb.shape[1]*3, QImage.Format.Format_RGB888).copy()
                        pix = QPixmap.fromImage(qimg)
                        raise RuntimeError('raw done')
                    from PIL import Image, ImageOps
                    try:
                        from pillow_heif import register_heif_opener; register_heif_opener()
                    except Exception: pass
                    im = ImageOps.exif_transpose(Image.open(path)).convert('RGBA')
                    data = im.tobytes('raw', 'RGBA')
                    qimg = QImage(data, im.width, im.height, im.width*4, QImage.Format.Format_RGBA8888).copy()
                    pix = QPixmap.fromImage(qimg)
                except RuntimeError:
                    pass
                except Exception:
                    pix = QPixmap()
            if pix.isNull(): QMessageBox.warning(self, 'エラー', '画像を開けませんでした'); return
            self.canvas.pan = QPoint(0, 0); self.undo_stack = []; self.canvas.last_draw = None; self.canvas.last_fill = None
            self.canvas.mode = None; self.canvas.crop_rect = None; self.canvas.start = None; self.canvas.cur = None
            self.zoom_spin.blockSignals(True); self.zoom_spin.setValue(100); self.zoom_spin.blockSignals(False); self.refresh_cursor()
            self.canvas.set_pix(pix); self.canvas.base_pix = QPixmap(pix); self.fit_zoom()
    def move(self, d):
        if self.files and 0 <= self.idx + d < len(self.files) and self.confirm_discard():
            self.idx += d; self.show_file(self.files[self.idx])
    def set_image_pix(self, pix, keep_last=False, keep_fill=False):
        if not keep_last: self.canvas.last_draw = None
        if not keep_fill: self.canvas.last_fill = None  # 古い塗りを透過率で蘇らせない
        self.canvas.crop_rect = None; self.canvas._crop_drag = None; self.canvas._crop_move = None
        if self.canvas.mode == 'crop':
            self.canvas.mode = None; self.canvas.start = None; self.canvas.cur = None; self.refresh_cursor()
        if self.canvas.pix:
            self.undo_stack.append((QPixmap(self.canvas.pix), self.dirty))
            del self.undo_stack[:-20]  # 戻せるのは直近20回まで（メモリ対策）
        self.canvas.set_pix(pix); self.dirty = True
    def erase_all(self):
        c=self.canvas
        if c.pix and getattr(c,'base_pix',None) and c.base_pix.size()==c.pix.size():
            self.set_image_pix(QPixmap(c.base_pix)); self.statusBar().showMessage('描画をすべて消しました')
        else:
            self.statusBar().showMessage('この画像では消去できません（元画像がありません）')
    def copy_image(self):
        # 動画表示中は前の画像が残っているので、コピーせず知らせる
        if self.video.isVisible() or not self.canvas.pix or self.canvas.pix.isNull():
            self.statusBar().showMessage('コピーできる画像がありません'); return
        QApplication.clipboard().setPixmap(self.canvas.pix)
        self.statusBar().showMessage('画像をコピーしました')
    def delete_file(self):
        if not getattr(self, 'current', None):
            self.statusBar().showMessage('削除できるファイルがありません'); return
        target = self.current
        msg = f'{target.name} をゴミ箱へ移しますか？' + ('\n保存していない編集は消えます。' if self.dirty else '')
        if QMessageBox.question(self, '削除', msg) != QMessageBox.StandardButton.Yes: return
        # 再生中の動画はファイルをつかんでいるので、先に止めて離す
        self.player.stop(); self.player.setSource(QUrl())
        # 完全削除ではなくゴミ箱へ（間違えても戻せる）
        if not QFile(str(target)).moveToTrash():
            QMessageBox.warning(self, 'エラー', 'ゴミ箱へ移せませんでした。ファイルはそのままです。')
            if target.suffix.lower() in VID: self.show_file(target)
            return
        if target in self.files: self.files.remove(target)
        self.dirty = False; self.undo_stack = []
        if self.files:
            self.idx = min(self.idx, len(self.files)-1); self.show_file(self.files[self.idx])
        else:
            self.current = None; self.video.hide(); self.seek.hide(); self.canvas.show()
            self.canvas.set_pix(QPixmap()); self.canvas.base_pix=None; self.setWindowTitle(f'Narra.Photo&Movie v{VERSION}')
        self.statusBar().showMessage('ゴミ箱へ移しました')
    def undo(self):
        if self.undo_stack:
            pix, was_dirty = self.undo_stack.pop()
            self.canvas.last_draw = None; self.canvas.last_fill = None
            self.canvas.set_pix(pix); self.dirty = was_dirty
            self.statusBar().showMessage('編集を1つ戻しました')
        else:
            self.statusBar().showMessage('戻せる編集がありません（編集した直後に押してください）')
    def rotate(self):
        if self.canvas.pix:
            base=getattr(self.canvas,'base_pix',None)
            if base and base.size()==self.canvas.pix.size():
                self.canvas.base_pix=base.transformed(QTransform().rotate(90), Qt.TransformationMode.SmoothTransformation)
            self.set_image_pix(self.canvas.pix.transformed(QTransform().rotate(90), Qt.TransformationMode.SmoothTransformation))
    def save(self):
        if self.current and self.canvas.pix and self.current.suffix.lower() in RAW | {'.heic', '.heif', '.avif'}:
            QMessageBox.information(self, '保存', 'この形式は元のファイルへ上書き保存できません。「名前を付けて保存」でPNGかJPEGとして保存してください。元のファイルは変更されません。')
            self.save_as(); return
        if self.current and self.canvas.pix and self.current.suffix.lower() in IMG:
            if self.canvas.pix.save(str(self.current)):
                self.dirty = False; self.undo_stack = [(px, True) for px, _ in self.undo_stack]; self.statusBar().showMessage('保存しました')
            else:
                QMessageBox.warning(self, 'エラー',
                    'この形式では上書き保存できませんでした。「名前を付けて保存」でPNGかJPEGを選んでください。')
    def save_as(self):
        if not self.canvas.pix: return
        path, _ = QFileDialog.getSaveFileName(self, '名前を付けて保存', '', 'PNG (*.png);;JPEG (*.jpg)')
        if path:
            if not Path(path).suffix: path += '.png'
            if self.canvas.pix.save(path):
                self.dirty = False; self.undo_stack = [(px, True) for px, _ in self.undo_stack]; self.statusBar().showMessage('保存しました')
            else:
                QMessageBox.warning(self, 'エラー', '保存できませんでした')
    def toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState: self.player.pause()
        else: self.player.play()
    def cut_video(self):
        if not self.current or self.current.suffix.lower() not in VID:
            QMessageBox.information(self, '動画カット', '動画を開いてください'); return
        spec, ok = QInputDialog.getText(self, '動画カット',
            '残す区間を「開始-終了,開始-終了」の秒数で入力（例: 0-10,20-35）')
        if not ok or not spec.strip(): return
        try:
            segs = []
            for part in spec.split(','):
                a, b = part.split('-'); segs.append((float(a), float(b)))
        except ValueError:
            QMessageBox.warning(self, 'エラー', '入力形式が正しくありません'); return
        if any(a < 0 or b <= a for a, b in segs):
            QMessageBox.warning(self, 'エラー', '区間は「開始<終了」で入力してください'); return
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            QMessageBox.warning(self, 'エラー',
                'ffmpeg が見つかりません。Narra.PM.exe と同じフォルダに ffmpeg.exe を置いてください。'); return
        out, _ = QFileDialog.getSaveFileName(self, '保存先', '', 'MP4 (*.mp4)')
        if not out: return
        def run(with_audio):
            if with_audio:
                filters = ''.join(f'[0:v]trim={a}:{b},setpts=PTS-STARTPTS[v{i}];[0:a]atrim={a}:{b},asetpts=PTS-STARTPTS[a{i}];'
                                  for i, (a, b) in enumerate(segs))
                concat_in = ''.join(f'[v{i}][a{i}]' for i in range(len(segs)))
                fc = filters + f'{concat_in}concat=n={len(segs)}:v=1:a=1[outv][outa]'
                maps = ['-map', '[outv]', '-map', '[outa]']
            else:
                filters = ''.join(f'[0:v]trim={a}:{b},setpts=PTS-STARTPTS[v{i}];'
                                  for i, (a, b) in enumerate(segs))
                concat_in = ''.join(f'[v{i}]' for i in range(len(segs)))
                fc = filters + f'{concat_in}concat=n={len(segs)}:v=1:a=0[outv]'
                maps = ['-map', '[outv]']
            cmd = [ffmpeg, '-y', '-i', str(self.current), '-filter_complex', fc] + maps + [out]
            kw = {'creationflags': subprocess.CREATE_NO_WINDOW} if sys.platform == 'win32' else {}
            return subprocess.run(cmd, capture_output=True, **kw)
        r = run(True)
        if r.returncode != 0: r = run(False)  # 音声のない動画向けに映像のみで再試行
        if r.returncode == 0:
            QMessageBox.information(self, '完了', '動画を保存しました')
        else:
            QMessageBox.warning(self, 'エラー', r.stderr.decode(errors='ignore')[-500:])
    def paste_clipboard(self):
        img = QApplication.clipboard().image()
        if img.isNull():
            self.statusBar().showMessage('クリップボードに画像がありません'); return
        if not self.confirm_discard(): return
        if self.canvas.pending_text:
            self.canvas.cancel_text()
            if getattr(self, '_text_ctl', None): self._text_ctl.accept()
        self.player.stop(); self.canvas.show(); self.video.hide(); self.seek.hide()
        self.current = None; self.files = []; self.idx = -1; self.undo_stack = []
        self.canvas.mode = None; self.canvas.crop_rect = None; self.canvas.start = None; self.canvas.cur = None; self.canvas.zoom = 1.0; self.canvas.pan = QPoint(0, 0); self.canvas.last_draw = None; self.canvas.last_fill = None
        self.zoom_spin.blockSignals(True); self.zoom_spin.setValue(100); self.zoom_spin.blockSignals(False)
        self.canvas.set_pix(QPixmap.fromImage(img)); self.canvas.base_pix=QPixmap.fromImage(img); self.dirty = True; self.fit_zoom(); self.refresh_cursor()
        self.setWindowTitle(f'Narra.Photo&Movie v{VERSION} - 貼り付け画像')
        self.statusBar().showMessage('貼り付けました。保存は「名前を付けて保存」からどうぞ')
    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self.canvas.mode == 'crop':
            self.canvas.crop_rect = None; self.canvas.mode = None
            self.canvas.start = None; self.canvas.cur = None; self.canvas._crop_drag = None; self.canvas._crop_move = None
            self.canvas.update(); self.refresh_cursor(); self.statusBar().showMessage('切り取りをやめました')
        elif e.modifiers() & Qt.KeyboardModifier.ControlModifier and e.key() == Qt.Key.Key_Z: self.undo()
        elif e.modifiers() & Qt.KeyboardModifier.ControlModifier and e.key() == Qt.Key.Key_V: self.paste_clipboard()
        elif e.key() == Qt.Key.Key_Left: self.move(-1)
        elif e.key() == Qt.Key.Key_Right: self.move(1)
        elif e.key() == Qt.Key.Key_Space: self.toggle_play()
        else: super().keyPressEvent(e)

if __name__ == '__main__':
    app = QApplication(sys.argv)
    win = Main(); win.show()
    if len(sys.argv) > 1: win.load(Path(sys.argv[1]))
    sys.exit(app.exec())
