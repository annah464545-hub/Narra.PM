"""Narra.Photo&Movie (Narra.PM) - simple photo/movie viewer & light editor."""
import bisect, math, os, re, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path
from PyQt6.QtCore import Qt, pyqtSignal, QEvent, QRect, QPoint, QPointF, QSize, QUrl, QFile, QFileInfo, QTimer, QSettings
from PyQt6.QtGui import QPixmap, QPainter, QPen, QColor, QFont, QIcon, QImage, QImageReader, QPalette, QTransform, QAction, QPolygon, QPainterPath
from PyQt6.QtWidgets import (QApplication, QMainWindow, QLabel, QFileDialog, QToolBar,
    QMessageBox, QInputDialog, QDockWidget, QTabWidget, QTreeWidget, QTreeWidgetItem, QColorDialog, QSlider, QWidget, QVBoxLayout, QBoxLayout, QHBoxLayout, QPushButton, QDialog, QProgressDialog, QSpinBox, QDialogButtonBox, QPlainTextEdit, QLabel as _QL)
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
from PyQt6.QtMultimediaWidgets import QVideoWidget

VERSION = '0.1.149'
RAW = {'.cr2','.cr3','.nef','.arw','.dng','.orf','.rw2','.raf','.pef','.srw','.x3f','.erf','.kdc','.mrw','.nrw','.rwl','.iiq','.3fr','.fff'}
IMG = {'.jpg','.jpeg','.png','.bmp','.gif','.webp','.tif','.tiff','.heic','.heif','.avif','.ico','.ppm','.pgm','.pbm','.pnm','.tga','.dds','.jp2','.j2k','.jpf','.jpx','.pcx','.sgi','.xbm','.xpm'} | RAW
VID = {'.mp4','.mkv','.mov','.avi','.webm','.wmv','.m4v'}
ARC = {'.zip','.cbz'}

def heart_path(x, y, w, h):
    pts=[]
    for i in range(721):
        t=2*math.pi*i/720
        px=16*math.sin(t)**3
        py=13*math.cos(t)-5*math.cos(2*t)-2*math.cos(3*t)-math.cos(4*t)
        # 下部は直線寄りに広げる。広げ始め（py=0）で傾きが急に変わると両脇に折れ目が出るため、
        # 滑らかな増え方（smoothstep）にし、上部（py>=0）は変えない。
        if py<0:
            s=(-py)/17; px*=1+0.2*s*s*(3-2*s)
        pts.append((px,py))
    xs=[a for a,b in pts]; ys=[b for a,b in pts]
    path=QPainterPath()
    for i,(px,py) in enumerate(pts):
        X=x+(px-min(xs))/(max(xs)-min(xs))*w; Y=y+(max(ys)-py)/(max(ys)-min(ys))*h
        path.moveTo(X,Y) if i==0 else path.lineTo(X,Y)
    path.closeSubpath(); return path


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

def _expand_border(data, bpl, w, h, seen, comp, bbox, target=None):
    # 「枠線ごと塗りつぶし」用: 塗れた内側に接する色（＝枠線の色）を特定し、
    # その色の範囲だけを上下左右へ広げる。固定ピクセル数で広げると、太い枠は
    # 上下が残り、細い枠では周囲まで塗ってしまうため、色で止める。
    # data は BGRA のバイト列、seen は塗る範囲のマスク（bytearray、更新する）。
    # 戻り値は広がった後の bbox。枠線らしい色が無ければ bbox はそのまま。
    bx0, by0, bx1, by1 = bbox
    def color_at(x, y):
        o = y * bpl + x * 4
        return (data[o], data[o + 1], data[o + 2])
    def close(c1, c2, tol):
        return all(abs(a - b) <= tol for a, b in zip(c1, c2))
    # 外側の色: 塗れた範囲の少し外側の矩形のふちで一番多い色
    margin = 24
    ex0, ey0 = max(0, bx0 - margin), max(0, by0 - margin)
    ex1, ey1 = min(w - 1, bx1 + margin), min(h - 1, by1 + margin)
    outside_counts = {}
    ring = ([(x, ey0) for x in range(ex0, ex1 + 1, 4)] + [(x, ey1) for x in range(ex0, ex1 + 1, 4)]
            + [(ex0, y) for y in range(ey0, ey1 + 1, 4)] + [(ex1, y) for y in range(ey0, ey1 + 1, 4)])
    for x, y in ring:
        if not seen[y * w + x]:
            c = color_at(x, y); outside_counts[c] = outside_counts.get(c, 0) + 1
    outside = max(outside_counts, key=outside_counts.get) if outside_counts else None
    # 内側に接する画素の色を数える（左右の隣と、最上段・最下段の上下の隣）
    rows = {}
    for y, x0, x1 in comp:
        rows.setdefault(y, []).append((x0, x1))
    frontier = []
    for y, spans in rows.items():
        for x0, x1 in spans:
            if x0 > 0 and not seen[y * w + x0 - 1]: frontier.append((x0 - 1, y))
            if x1 < w - 1 and not seen[y * w + x1 + 1]: frontier.append((x1 + 1, y))
    for y in (by0, by1):
        yy = y - 1 if y == by0 else y + 1
        if 0 <= yy < h:
            for x0, x1 in rows.get(y, []):
                frontier += [(x, yy) for x in range(x0, x1 + 1) if not seen[yy * w + x]]
    # 枠線の色は、内側から1〜3px外側の画素で一番多い、外側の色とも内側の色とも
    # 違う色とする（境目のぼやけた画素だけを見ると枠線そのものの色を外すため）
    samples = list(frontier)
    for y, spans in rows.items():
        for x0, x1 in spans:
            samples += [(x0 - d, y) for d in (2, 3) if x0 - d >= 0 and not seen[y * w + x0 - d]]
            samples += [(x1 + d, y) for d in (2, 3) if x1 + d < w and not seen[y * w + x1 + d]]
    counts = {}
    for x, y in samples:
        c = color_at(x, y); counts[c] = counts.get(c, 0) + 1
    border = None
    for c, _n in sorted(counts.items(), key=lambda kv: -kv[1]):
        if (outside is None or not close(c, outside, 16)) and (target is None or not close(c, target, 30)):
            border = c; break
    if border is None:
        return bbox
    def dist2(c1, c2):
        return sum((a - b) ** 2 for a, b in zip(c1, c2))
    def is_border(x, y):
        c = color_at(x, y)
        if target is not None and close(c, target, 30):
            return False
        if outside is not None and close(c, outside, 16):
            return False
        # 枠線の色に近いか、境目のぼやけ（枠線と内側・外側の混ざり）で
        # 外側の色より枠線の色に近い画素までを枠線とする
        return close(c, border, 48)
    # 枠線らしい画素だけをたどって広げる（距離の上限付きで、同じ色の
    # 隣の物へ際限なく漏れないようにする）
    # 近い順に広げる（深さ優先だと遠回りの経路で距離の上限に当たってしまう）
    queue = []
    for x, y in frontier:
        if not seen[y * w + x] and is_border(x, y):
            seen[y * w + x] = 1; queue.append((x, y, 0))
    head = 0
    while head < len(queue):
        x, y, dist = queue[head]; head += 1
        bx0 = min(bx0, x); bx1 = max(bx1, x); by0 = min(by0, y); by1 = max(by1, y)
        if dist >= 12:
            continue
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h and not seen[ny * w + nx] and is_border(nx, ny):
                seen[ny * w + nx] = 1; queue.append((nx, ny, dist + 1))
    return (bx0, by0, bx1, by1)

class SeekBar(QWidget):
    sliderMoved = pyqtSignal(int); checkpointClicked = pyqtSignal(int); segmentClicked = pyqtSignal(int)
    def __init__(self):
        super().__init__(); self.setMinimumHeight(28); self.lo=0; self.hi=0; self.val=0; self.down=False; self.segs=[]; self.checks=[]; self.detail=None
    def setRange(self,a,b): self.lo,self.hi=a,b; self.update()
    def setValue(self,v): self.val=v; self.update()
    def value(self): return self.val
    def isSliderDown(self): return self.down
    def _range(self): return self.detail or (self.lo,self.hi)
    def _x(self,v):
        a,b=self._range(); return int((v-a)/max(b-a,1)*(self.width()-16))+8
    def _v(self,x):
        a,b=self._range(); return int(a+(x-8)/max(self.width()-16,1)*(b-a))
    def paintEvent(self,e):
        p=QPainter(self); p.fillRect(8,12,self.width()-16,4,QColor('#666'))
        for a,b,u in self.segs:
            p.fillRect(self._x(a*1000),12,max(self._x(b*1000)-self._x(a*1000),1),4,QColor('#1953E3' if u else '#e53935'))
        for c in self.checks: p.fillRect(self._x(c)-1,4,2,20,QColor('#fff'))
        p.setBrush(QColor('#4fc3f7')); p.drawEllipse(self._x(self.val)-6,8,12,12); p.end()
    def mousePressEvent(self,e):
        for c in self.checks:
            if abs(e.position().x()-self._x(c))<6: self.checkpointClicked.emit(c); return
        self._press_x=e.position().x()
        self.down=True; self.val=max(self._range()[0],min(self._range()[1],self._v(e.position().x()))); self.sliderMoved.emit(self.val); self.update()
    def mouseMoveEvent(self,e):
        if self.down: self.val=max(self._range()[0],min(self._range()[1],self._v(e.position().x()))); self.sliderMoved.emit(self.val); self.update()
    def mouseReleaseEvent(self,e):
        if self.down and abs(e.position().x()-getattr(self,'_press_x',0))<4 and not self.detail:
            v=self._v(e.position().x())
            for i,(a,b,u) in enumerate(self.segs):
                if a*1000<=v<=b*1000: self.segmentClicked.emit(i); break
        self.down=False

class Canvas(QLabel):
    def __init__(self, win):
        super().__init__(); self.win = win
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet('background:#111;color:#fff')
        self.pix = None; self.pm = None; self.mode = None; self.start = None; self.cur = None
        self.pen_color = QColor('#ff0000'); self.pen_w = 3; self.pen_style = Qt.PenStyle.SolidLine; self.zoom = 1.0
        self.pan = QPoint(0, 0); self._pan_from = None; self.shape_angle = 0; self.wave_width = 80; self.wave_pitch = 200;  # 幅=山頂から谷底までの全幅px、ピッチ=山から次の山までの距離px
        self.fill = False; self.fill_color = QColor(self.pen_color)  # 色は線・文字・塗りで兼用（透過率はfill_colorのalphaで保持）
        self.text_size = None; self.text_angle = 0; self.preview_angle = None; self.preview_text = None; self.pending_text = None; self.mouse_img = None; self.text_pos = None; self._text_drag = None; self.last_draw = None; self.drawn_shapes=[]; self._last_shape_idx=-1; self.last_fill = None; self.move_mode = False; self._move_from = None; self.crop_rect = None; self._crop_drag = None; self._crop_move = None; self.crop_aspect = None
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
    def eff_width(self, pen_w=None):
        w = self.pen_w if pen_w is None else pen_w
        return max(1, int(w * max(1, min(self.pix.width(), self.pix.height()) // 1000))) if self.pix else w
    def stored_pen_w(self):
        # 直前に描いたものの太さ（修正ペン用に太さを変えても描き直しで変わらない）
        ld = self.last_draw
        return ld[12] if ld and len(ld) > 12 else None
    def render_draw(self, base, a, b, mode, angle, color, style, fill, fc,
                    pen_w=None, fill_all=False, free_pts=None, wave=None):
        # 直前に描いたものを土台の上に描き直す共通処理（色・角度・太さ・線種・
        # 移動・透過率のどれで描き直しても同じ結果になるようにする）。
        # 「枠線ごと塗りつぶし」の図形は、枠線も塗りと同じ色・同じ透過率にする。
        # 塗りと枠線を半透明のまま重ね描きすると重なった帯だけ濃くなるため、
        # 一旦不透明で別に描いてから、全体を一度だけ重ねる。
        shapes = ('ellipse','rect','triangle','pentagon','star','balloon','heart')
        if fill_all and mode in shapes:
            overlay = QPixmap(base.size()); overlay.fill(Qt.GlobalColor.transparent)
            solid = QColor(fc); solid.setAlpha(255)
            p = QPainter(overlay)
            pen = QPen(solid, self.eff_width(pen_w), Qt.PenStyle.SolidLine)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap); pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            if angle:
                ctr = QRect(a, b).normalized().center()
                p.translate(ctr.x(), ctr.y()); p.rotate(angle); p.translate(-ctr.x(), -ctr.y())
            old_mode, old_fill, old_fc = self.mode, self.fill, self.fill_color
            self.mode = mode; self.fill = True; self.fill_color = solid
            self.draw_shape(p, a, b, self.head_len(pen_w))
            self.mode, self.fill, self.fill_color = old_mode, old_fill, old_fc
            p.end()
            pix = QPixmap(base); p = QPainter(pix)
            p.setOpacity(fc.alpha() / 255); p.drawPixmap(0, 0, overlay); p.end()
            return pix
        pix = QPixmap(base); p = QPainter(pix)
        pen = QPen(color, self.eff_width(pen_w), style); pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        if angle:
            ctr = a if mode in ('line','polyline','curve','arrow','darrow','freehand') \
                else QRect(a, b).normalized().center()
            p.translate(ctr.x(), ctr.y()); p.rotate(angle); p.translate(-ctr.x(), -ctr.y())
        if mode == 'freehand' and free_pts:
            p.drawPolyline(QPolygon(free_pts))
        else:
            old_mode, old_fill, old_fc = self.mode, self.fill, self.fill_color
            old_wave = (self.wave_width, self.wave_pitch)
            if wave: self.wave_width, self.wave_pitch = wave
            self.mode = mode; self.fill = fill; self.fill_color = fc
            self.draw_shape(p, a, b, self.head_len(pen_w))
            self.mode, self.fill, self.fill_color = old_mode, old_fill, old_fc
            self.wave_width, self.wave_pitch = old_wave
        p.end()
        return pix
    def resizeEvent(self, e): super().resizeEvent(e); self.update_view()
    def _to_img(self, p):
        if not self.pix or not self.pm: return p
        ox, oy = self._origin()
        x = (p.x()-ox) * self.pix.width() / max(self.pm.width(),1)
        y = (p.y()-oy) * self.pix.height() / max(self.pm.height(),1)
        return QPoint(int(x), int(y))
    def mousePressEvent(self, e):
        if getattr(self,'move_mode',False) and (self.pending_text or not self.last_draw or self.mode in ('fill','fill_all','erase_part','erase_pen','crop')):
            self.move_mode = False; self._move_from = None  # 対象が無い／別モードでは移動にしない
        if getattr(self,'move_mode',False) and self.last_draw and self.pix:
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
            self.win.undo_stack.append((QPixmap(self.pix), self.win.dirty, QPixmap(self.base_pix) if getattr(self,'base_pix',None) else None)); self._erasing=True; self._erase_last=self._to_img(e.position().toPoint()); self.erase_at(self._erase_last); return
        if self.mode in ('fill','fill_all') and self.pix:
            self.flood_fill(self._to_img(e.position().toPoint()), self.mode=='fill_all'); return
        if self.mode and self.pix:
            self.start = self._to_img(e.position().toPoint()); self.cur = self.start
        elif self.pix and self.can_pan():
            self._pan_from = (e.position().toPoint(), QPoint(self.pan))
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
    def mouseDoubleClickEvent(self, e):
        if getattr(self.win, '_frame_pending', None) and self.crop_rect is not None and self.pix:
            self.win._frame_confirm(); return
        if self.mode == 'crop' and self.crop_rect is not None and self.pix:
            r = self.crop_rect.intersected(self.pix.rect()); self.crop_rect = None; self.mode = None; self.drawn_shapes = []
            self.start = None; self.cur = None
            base=getattr(self,'base_pix',None)
            cropped_base=base.copy(r) if base and base.size()==self.pix.size() else None
            self.win.set_image_pix(self.pix.copy(r))  # 戻す用に切り取り前の元画像を積んでから差し替える
            if cropped_base is not None: self.base_pix=cropped_base
            self.win.refresh_cursor()
            self.win.statusBar().showMessage('切り取りました')
    def erase_at(self, pt):
        base=getattr(self,'base_pix',None)
        if not base or base.size()!=self.pix.size():
            self.win.statusBar().showMessage('この画像では消去できません（元画像がありません）'); return
        r=max(2,self.pen_w*2)
        self.last_draw=None; self.last_fill=None; self.move_mode=False; self._move_from=None; self.drawn_shapes=[]  # 消した部分を色・角度・塗りで蘇らせない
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
        self.drawn_shapes=[]
        self.win.set_image_pix(QPixmap.fromImage(img))
    def sync_drawn_shape(self):
        # 直前に描いた図形の最終状態（移動・角度・色・太さ・塗り）を記録へ反映する。
        # 直前に描いた図形は記録の最後のものと対応する。
        ld = self.last_draw; i = getattr(self, '_last_shape_idx', -1)
        if ld and ld[3] in ('ellipse','rect','triangle','pentagon','star','balloon','heart') and 0 <= i < len(self.drawn_shapes):
            self.drawn_shapes[i] = ld
    def flood_fill(self, pt, with_border=False):
        # 描いた図形の内側は、元画像の図柄を拾わず図形の形そのもので塗る
        self.sync_drawn_shape()
        if getattr(self,'drawn_shapes',None) or (getattr(self,'base_pix',None) and self.base_pix.size()==self.pix.size()):
            # 描いた図形の線だけを境界にして塗る。元画像の線は拾わない。
            # ハートとハートの間など、図形の外側の囲まれた部分も塗れる。
            barrier=QPixmap(self.pix.size()); barrier.fill(QColor(0,0,0))
            if getattr(self,'base_pix',None) and self.base_pix.size()==self.pix.size():
                _ci=self.pix.toImage().convertToFormat(QImage.Format.Format_ARGB32); _bi=self.base_pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
                _bimg=QImage(self.pix.size(),QImage.Format.Format_ARGB32); _bimg.fill(QColor(0,0,0))
                for _y in range(_ci.height()):
                    for _x in range(_ci.width()):
                        if _ci.pixel(_x,_y)!=_bi.pixel(_x,_y): _bimg.setPixel(_x,_y,0xffffffff)
                barrier=QPixmap.fromImage(_bimg)
            for ld in self.drawn_shapes:
                if ld[0].size()==self.pix.size():
                    barrier=self.render_draw(barrier,ld[1],ld[2],ld[3],ld[4],QColor(255,255,255),Qt.PenStyle.SolidLine,False,QColor(255,255,255),pen_w=ld[12] if len(ld)>12 else None)
            bimg=barrier.toImage().convertToFormat(QImage.Format.Format_ARGB32)
            w,h,bpl=bimg.width(),bimg.height(),bimg.bytesPerLine()
            ptr=bimg.bits(); ptr.setsize(bimg.sizeInBytes()); data=bytes(ptr)
            if not (0<=pt.x()<w and 0<=pt.y()<h): return
            def blocked(x,y): return data[y*bpl+x*4]>128 or self.pix.toImage().pixelColor(x,y).alpha()<128
            if blocked(pt.x(),pt.y()): return
            seen=bytearray(w*h); stack=[(pt.x(),pt.y())]; runs=[]
            while stack:
                x,y=stack.pop()
                if seen[y*w+x] or blocked(x,y): continue
                x0=x
                while x0>0 and not seen[y*w+x0-1] and not blocked(x0-1,y): x0-=1
                x1=x
                while x1<w-1 and not seen[y*w+x1+1] and not blocked(x1+1,y): x1+=1
                seen[y*w+x0:y*w+x1+1]=b'\x01'*(x1-x0+1); runs.append((y,x0,x1))
                for yy in (y-1,y+1):
                    if 0<=yy<h:
                        xx=x0
                        while xx<=x1:
                            if not seen[yy*w+xx] and not blocked(xx,yy): stack.append((xx,yy)); 
                            xx+=1
            fill=QColor(self.fill_color); fill.setAlpha(255); self.fill_color=QColor(fill)
            base_pix=QPixmap(self.pix); img=base_pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
            ptr=img.bits(); ptr.setsize(img.sizeInBytes()); buf=bytearray(ptr)
            _blend_runs(buf,img.bytesPerLine(),runs,fill); ptr[:]=buf
            self.last_fill=(base_pix,runs,QColor(fill))
            self.win.set_image_pix(QPixmap.fromImage(img),keep_fill=True)
            self.win.statusBar().showMessage('しっかり塗りつぶしました')
            return
        _sel = next(((i, x) for i, x in reversed(list(enumerate(getattr(self,'drawn_shapes',[]))))
                     if x[0].size() == self.pix.size() and QRect(x[1],x[2]).normalized().contains(pt)), None)
        _sel_idx, ld = _sel if _sel else (-1, None)
        if ld is None and self.last_draw and self.last_draw[0].size() == self.pix.size():
            ld = self.last_draw
        if ld and ld[3] in ('ellipse','rect','triangle','pentagon','star','balloon','heart'):
            _old_base, a, b, mode, angle, color, style = ld[:7]
            # 直前に描いた図形は描く前の土台から描き直す（移動・角度で残像が出ない）。
            # それより前の図形は今の画像の上に塗る。描く前の土台を使うと、
            # その後に描いた線・文字・図形まで消えてしまうため。
            base = _old_base if ld is self.last_draw or (self.last_draw and ld == self.last_draw) else QPixmap(self.pix)
            if QRect(a, b).normalized().contains(pt):
                # 「枠線内」は枠線を残し、「枠線ごと」は枠線も塗りと同じ色・
                # 同じ透過率にする。どちらを選んだかは直前に描いたものに残し、
                # その後の色・角度・太さ・移動・透過率の描き直しでも保つ。
                fc = QColor(self.fill_color); fc.setAlpha(255); self.fill_color = fc
                self.last_draw = (base, a, b, mode, angle, color, style, True, QColor(fc)) \
                    + tuple(ld[9:13]) + (bool(with_border), ld[14] if len(ld)>14 else color)
                pix = self.render_draw(base, a, b, mode, angle, ld[14] if len(ld)>14 else color, style, True, fc,
                                       pen_w=ld[12] if len(ld) > 12 else None,
                                       fill_all=with_border)
                if 0 <= _sel_idx < len(self.drawn_shapes):
                    self.drawn_shapes[_sel_idx] = self.last_draw
                self._last_shape_idx = _sel_idx
                self.win.set_image_pix(pix, keep_last=True)
                self.win.statusBar().showMessage(
                    '図形を枠線ごとしっかり塗りつぶしました。透けさせたい時は「透過率」で調整できます'
                    if with_border else '図形の内側をしっかり塗りつぶしました')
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
        # 境界のぼやけたピクセル（アンチエイリアスの縁）も塗る。ただし
        # 囲んでいる線そのもの（元の色と大きく違うピクセル）までは塗らない
        # ので、線が1ピクセルずつ削れて細くなることはない。
        seen = bytearray(w * h)
        for y, x0, x1 in comp:
            seen[y * w + x0:y * w + x1 + 1] = b'\x01' * (x1 - x0 + 1)
        if with_border and bx0 > 0 and by0 > 0 and bx1 < w - 1 and by1 < h - 1:
            # 枠線の色の範囲まで広げる（上下左右とも。固定ピクセル数では
            # 太い枠の上下が残り、細い枠では周囲まで塗ってしまう）
            bx0, by0, bx1, by1 = _expand_border(data, bpl, w, h, seen, comp,
                                                (bx0, by0, bx1, by1), (tb, tg, tr))
        for _dil_i in range(1):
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
            seen = dil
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
            self.sync_drawn_shape()
            self.last_draw = (QPixmap(self.pix), QPoint(self.start), QPoint(end), self.mode, angle, QColor(self.pen_color), self.pen_style, self.fill, QColor(self.fill_color), free_pts, self.wave_width, self.wave_pitch, self.pen_w, False, QColor(self.pen_color))
            if self.mode in ('ellipse','rect','triangle','pentagon','star','balloon','heart'):
                self.drawn_shapes.append(self.last_draw); self._last_shape_idx = len(self.drawn_shapes) - 1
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
    def head_len(self, pen_w=None):
        return max(14, min(32, 12 + (self.pen_w if pen_w is None else pen_w) * 2))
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
                p.drawPath(heart_path(r.x(), r.y(), r.width(), r.height()))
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
                if self.mode == 'crop' and getattr(self.win, '_frame_pending', None):
                    rr = QRect(a, b).normalized(); st = getattr(self.win, '_frame_state', None) or {}
                    bw = st.get('w', 0)
                    p.setPen(QPen(QColor('#1953E3'), 1, Qt.PenStyle.DashLine)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawRect(rr)
                    p.save(); p.translate(rr.x(), rr.y()); p.scale(sx, sy)
                    if bw > 0:
                        pen = QPen(st.get('color', QColor('#1953E3')), bw); pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                    else:
                        pen = QPen(QColor('#1953E3'), max(1.0, 2 / max(sx, 0.01)), Qt.PenStyle.DashLine)
                    p.setPen(pen)
                    if bw>0: p.drawPath(self.win._frame_path(self.win._frame_pending, self.crop_rect.width(), self.crop_rect.height(), bw / 2 if bw > 0 else 0))
                    p.restore()
                    p.setPen(QPen(QColor('#1953E3'), 1)); p.setBrush(QColor('#ffffff'))
                    for hx in (rr.left(), (rr.left() + rr.right()) // 2, rr.right()):
                        for hy in (rr.top(), (rr.top() + rr.bottom()) // 2, rr.bottom()):
                            if hx == (rr.left() + rr.right()) // 2 and hy == (rr.top() + rr.bottom()) // 2: continue
                            p.drawRect(hx - 4, hy - 4, 8, 8)
                elif self.mode == 'crop':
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
        super().__init__(); _pm=QPixmap(); _pm.loadFromData(__import__('base64').b64decode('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')); _ic=QIcon(); [_ic.addPixmap(_pm.scaled(n,n,Qt.AspectRatioMode.IgnoreAspectRatio,Qt.TransformationMode.SmoothTransformation)) for n in (16,24,32,48,64,128,256)]; self.setWindowIcon(_ic); QApplication.instance().setWindowIcon(_ic); self.setWindowTitle(f'Narra.Photo&Movie v{VERSION}'); self.resize(1100, 750)
        self.files = []; self.idx = -1; self.current = None; self.dirty = False; self.undo_stack = []
        self.canvas = Canvas(self)
        self.video = QVideoWidget(); self.video.hide()
        self.player = QMediaPlayer(); self.audio = QAudioOutput(); self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.seek = SeekBar(); self.seek.hide()
        self.player.positionChanged.connect(lambda p: None if self.seek.isSliderDown() else self.seek.setValue(p))
        self.player.durationChanged.connect(lambda d: (self.seek.setRange(0, d), self._cut_refresh() if hasattr(self,'cut_label') else None))
        self.seek.sliderMoved.connect(self.player.setPosition); self.seek.checkpointClicked.connect(lambda c: self._detail(c)); self.seek.segmentClicked.connect(self._toggle_seg)
        central = QWidget(); lay = QVBoxLayout(central)
        lay.addWidget(self.canvas, 1); lay.addWidget(self.video, 1); lay.addWidget(self.seek)
        self.cut_panel = QWidget(); cp = QVBoxLayout(self.cut_panel)
        row = QHBoxLayout(); self.cut_start = None; self.cut_end = None; self.cut_segs = []
        self.cut_label = QLabel('開始 - / 終了 -')
        for t, fn in [('チェック', self._cut_check), ('使用', lambda: self._cut_add(True)), ('不要', lambda: self._cut_add(False)), ('◀1フレーム', lambda: self._frame(-1)), ('1フレーム▶', lambda: self._frame(1)), ('最後を取り消し', self._cut_undo), ('カットして保存', self._cut_save)]:
            b = QPushButton(t); b.clicked.connect(fn); row.addWidget(b)
        cp.addLayout(row)
        # 音量はカット用パネルの中ではなく、動画を開いている間いつでも出しておく
        # （再生だけの時にもテレビ側で調整しなくて済むように）。前回の音量を覚える。
        self._settings=QSettings('Narra','PhotoMovie')
        try: _vol=max(0,min(100,int(self._settings.value('volume',50))))
        except (TypeError,ValueError): _vol=50
        self.vol_row=QWidget(); vrow=QHBoxLayout(self.vol_row); vrow.setContentsMargins(8,0,8,0)
        vrow.addWidget(QLabel('音量')); vol=QSlider(Qt.Orientation.Horizontal); vol.setRange(0,100); vol.setValue(_vol); self.audio.setVolume(_vol/100)
        self.vol_label=QLabel(f'{_vol}%')
        vol.valueChanged.connect(lambda v:(self.audio.setVolume(v/100),self.vol_label.setText(f'{v}%'),self._settings.setValue('volume',v)))
        vrow.addWidget(vol); vrow.addWidget(self.vol_label); self.vol_row.hide(); lay.addWidget(self.vol_row)
        cp.addWidget(self.cut_label); self.cut_panel.hide(); lay.addWidget(self.cut_panel)
        self.setCentralWidget(central)
        tb = QToolBar(); self.addToolBar(tb); tb.setMovable(False); tb.setIconSize(QSize(30,30)); tb.setStyleSheet('QToolButton{padding:6px 8px}')
        icon_color = self.palette().color(QPalette.ColorRole.WindowText)
        from PyQt6.QtWidgets import QToolButton, QMenu
        file_btn = QToolButton(); file_btn.setIcon(toolbar_icon('file', icon_color)); file_btn.setIconSize(QSize(30,30)); file_btn.setToolTip('ファイル'); file_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        fm = QMenu(file_btn); fm.setStyleSheet('QMenu{font-size:16px} QMenu::item{padding:8px 28px}')
        for label, fn in [('開く', self.open_file), ('貼り付け', self.paste_clipboard), ('保存', self.save), ('名前を付けて保存', self.save_as), ('印刷', self._print), ('PDF化', self._to_pdf)]:
            act = fm.addAction(label); act.triggered.connect(fn)
        file_btn.setMenu(fm); tb.addWidget(file_btn)
        for kind, tip, fn in [('prev','前の画像',lambda: self.move(-1)), ('next','次の画像',lambda: self.move(1)), ('undo','戻す',self.undo),
                          ('rotate','回転',self.rotate), ('crop','切り取り',self.start_crop), ('copy','コピー',self.copy_image), ('trash','削除',self.delete_file)]:
            a = QAction(toolbar_icon(kind, icon_color), '', self); a.setToolTip(tip); a.triggered.connect(fn); tb.addAction(a)
        # 右側の操作パネル（別窓にもできる）
        tabs = QTabWidget(); self.tabs = tabs
        def panel(items):
            w = QWidget(); lay = QVBoxLayout(w)
            for label, fn in items:
                b = QPushButton(label); b.clicked.connect(fn); lay.addWidget(b)
            lay.addStretch(1); return w
        # 階層表示: タブ「描画」の下は線／図形／塗りつぶしだけを最初に見せ、
        # グループ名をクリックした時だけ、その下の階層を開く（平置きにしない）。
        self._menu_btns = []; self._menu_bodies = []
        draw_w = QWidget(); dl = QBoxLayout(QBoxLayout.Direction.TopToBottom, draw_w); dl.setContentsMargins(4,2,4,2)
        def group(name, items):
            box = QWidget(); bl = QVBoxLayout(box); bl.setContentsMargins(2,2,2,2)
            head = QPushButton('▶ '+name); head.setStyleSheet('text-align:left;font-weight:bold')
            body = QWidget(); yl = QVBoxLayout(body); yl.setContentsMargins(12,0,0,0)
            for label, fn in items:
                b = QPushButton(label); b.setStyleSheet('text-align:left;border:none'); b.clicked.connect(fn); yl.addWidget(b)
                self._menu_btns.append((label,b,name))
            body.hide(); self._menu_bodies.append(body)
            head.clicked.connect(lambda: (body.setVisible(not body.isVisible()), head.setText(('▼ ' if body.isVisible() else '▶ ')+name)))
            bl.addWidget(head); bl.addWidget(body); bl.addStretch(1); dl.addWidget(box)
        group('線', [('╱ 直線',lambda:self.set_mode('line')),('⋀⋁ 折れ線',lambda:self.set_mode('polyline')),('〜 曲線',lambda:self.set_mode('curve')),('↗ 片矢印',lambda:self.set_mode('arrow')),('↔ 両矢印',lambda:self.set_mode('darrow')),('✎ フリーハンド',lambda:self.set_mode('freehand'))])
        group('図形', [('円形',lambda:self.set_mode('ellipse')),('三角',lambda:self.set_mode('triangle')),('四角',lambda:self.set_mode('rect')),('五角',lambda:self.set_mode('pentagon')),('星',lambda:self.set_mode('star')),('吹き出し',lambda:self.set_mode('balloon')),('ハート',lambda:self.set_mode('heart'))])
        group('塗りつぶし', [('枠線内塗りつぶし',lambda:self.set_mode('fill')),('枠線ごと塗りつぶし',lambda:self.set_mode('fill_all'))])
        group('文字', [('文字入力',lambda:self.set_mode('text'))])
        group('フォトフレーム', [('4:3',lambda:self._photo_frame('43')),('円形',lambda:self._photo_frame('circle')),('ハート',lambda:self._photo_frame('heart')),('枠線 ON  ○━━●',lambda:self._frame_border(not getattr(self,'_frame_border_on',True)))])
        group('消去', [('パーツ',lambda:self.set_mode('erase_part')),('全パーツ',lambda:self.erase_all()),('修正ペン',lambda:self.set_mode('erase_pen'))])
        self._shape_btns = {}; self._frame_toggle_btn = None; self._frame_circle_btn = None; self._frame_heart_btn = None
        for label,b,grp in self._menu_btns:
            if grp == 'フォトフレーム' and label.startswith('枠線'):
                self._frame_toggle_btn = b; QTimer.singleShot(0,self._frame_toggle_refresh)
            if grp == 'フォトフレーム' and label == '円形':
                self._frame_circle_btn = b
            if grp == 'フォトフレーム' and label == 'ハート':
                self._frame_heart_btn = b
            if label in ('円形','三角','四角','五角','星','吹き出し','ハート') and (grp == '図形' or (grp == 'フォトフレーム' and label in ('円形','ハート'))):
                if grp == '図形': self._shape_btns[label] = b
                b.setIcon(self.shape_icon(label, self.palette().color(QPalette.ColorRole.WindowText))); b.setIconSize(QSize(18,18))
        self._shape_icon_sel = ''
        dl.addStretch(1)
        tabs.addTab(draw_w, '描画')
        tabs.addTab(panel([('再生/停止', self.toggle_play), ('動画カット', lambda: self.cut_panel.setVisible(not self.cut_panel.isVisible()))]), '動画')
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
        float_btn = QPushButton(); float_btn.setIcon(toolbar_icon('detach', icon_color)); float_btn.setIconSize(QSize(18,18)); float_btn.setFixedSize(30,30)
        float_btn.clicked.connect(lambda: dock.setFloating(not dock.isFloating())); tl.addWidget(float_btn)
        dock.setTitleBarWidget(title_w)
        def _warm():
            for bd in self._menu_bodies:
                bd.show(); bd.ensurePolished(); bd.layout().activate(); bd.hide()
        QTimer.singleShot(0, _warm)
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
        move_btn = self.pkg_move_btn = QPushButton('移動'); move_btn.clicked.connect(self.pkg_move); pl.addWidget(move_btn)
        self.pkg_ok = QPushButton('OK'); self.pkg_ok.setStyleSheet('background:#1953E3;color:white;font-weight:bold;padding:8px;border-radius:6px')
        self.pkg_ok.clicked.connect(self.pkg_confirm); pl.addWidget(self.pkg_ok)
        close_btn = QPushButton('閉じる'); close_btn.clicked.connect(lambda: (setattr(self.canvas,'move_mode',False), setattr(self.canvas,'_move_from',None), self.pkg.hide())); pl.addWidget(close_btn)
        self.pkg = pkg; pkg.installEventFilter(self)  # ×で閉じた時も移動モードを解除する
        self.setAcceptDrops(True)
        for w in [central]+central.findChildren(QWidget): w.setAcceptDrops(True); w.installEventFilter(self)
        self.statusBar().showMessage('ファイルを開いてください（ドラッグ＆ドロップもできます）')
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls(): e.acceptProposedAction()
    def dropEvent(self, e):
        for u in e.mimeData().urls():
            path = Path(u.toLocalFile())
            if path.suffix.lower() in IMG | VID | ARC | {'.lnk','.pdf','.docx','.xlsx'}:
                self.load(path); break
    def confirm_discard(self):
        if getattr(self, '_frame_pending', None):
            r = QMessageBox.question(self, 'フォトフレーム未確定', 'フォトフレームの調整が確定されていません。破棄して移動しますか？')
            return r == QMessageBox.StandardButton.Yes
        if not self.dirty: return True
        r = QMessageBox.question(self, '未保存の編集', '編集が保存されていません。破棄して移動しますか？')
        return r == QMessageBox.StandardButton.Yes
    def shape_icon(self, label, color):
        # 図形アイコンは全部同じ線画・同じ太さで描く。色は呼び出し側が決める
        # （通常はテーマの文字色、選択中は水色ハイライトの上で読める黒）。
        pm=QPixmap(36,36); pm.fill(Qt.GlobalColor.transparent); pp=QPainter(pm); pp.setRenderHint(QPainter.RenderHint.Antialiasing)
        pp.setPen(QPen(color,2.5)); pp.setBrush(Qt.BrushStyle.NoBrush)
        if label=='円形': pp.drawEllipse(6,6,24,24)
        elif label=='三角': pp.drawPolygon(QPolygon([QPoint(18,5),QPoint(32,30),QPoint(4,30)]))
        elif label=='四角': pp.drawRect(6,6,24,24)
        elif label=='五角': pp.drawPolygon(QPolygon([QPoint(int(18+14*math.cos(-math.pi/2+i*2*math.pi/5)),int(18+14*math.sin(-math.pi/2+i*2*math.pi/5))) for i in range(5)]))
        elif label=='星': pp.drawPolygon(QPolygon([QPoint(int(18+(15 if i%2==0 else 6)*math.cos(-math.pi/2+i*math.pi/5)),int(18+(15 if i%2==0 else 6)*math.sin(-math.pi/2+i*math.pi/5))) for i in range(10)]))
        elif label=='吹き出し': pp.drawEllipse(4,6,28,20); pp.drawLine(12,25,9,33); pp.drawLine(9,33,19,26)
        elif label=='ハート': pp.drawPath(heart_path(5,5,26,26))
        pp.end(); return QIcon(pm)
    def refresh_cursor(self):
        c = self.canvas
        labels={'line':'直線','polyline':'折れ線','curve':'曲線','arrow':'片矢印','darrow':'両矢印','freehand':'フリーハンド','ellipse':'円形','triangle':'三角','rect':'四角','pentagon':'五角','star':'星','balloon':'吹き出し','heart':'ハート','fill':'枠線内塗りつぶし','fill_all':'枠線ごと塗りつぶし','text':'文字入力','erase_part':'パーツ','erase_pen':'修正ペン'}
        groups={'line':'線','polyline':'線','curve':'線','arrow':'線','darrow':'線','freehand':'線','ellipse':'図形','triangle':'図形','rect':'図形','pentagon':'図形','star':'図形','balloon':'図形','heart':'図形','fill':'塗りつぶし','fill_all':'塗りつぶし','text':'文字','erase_part':'消去','erase_pen':'消去'}
        _frame_sel = {'43':'4:3','circle':'円形','heart':'ハート'}.get(getattr(self,'_frame_pending',None))
        for label,b,grp in getattr(self,'_menu_btns',[]):
            sel = (grp == 'フォトフレーム' and label == _frame_sel) or (labels.get(c.mode) and grp == groups.get(c.mode) and label.endswith(labels[c.mode]) and not (c.mode=='erase_part' and label=='全パーツ'))
            b.setStyleSheet('text-align:left;border:none;background:#add8e6;color:#000' if sel else 'text-align:left;border:none')
        # 選択中の図形アイコンだけ黒に描き直す（白い線画は水色ハイライトに埋もれる）。
        sel_shape = labels.get(c.mode) if labels.get(c.mode) in getattr(self,'_shape_btns',{}) else None
        if sel_shape != getattr(self,'_shape_icon_sel',''):
            self._shape_icon_sel = sel_shape
            for label,b in getattr(self,'_shape_btns',{}).items():
                b.setIcon(self.shape_icon(label, QColor('#000000') if label==sel_shape else self.palette().color(QPalette.ColorRole.WindowText)))
        if _frame_sel != getattr(self,'_frame_icon_sel',''):
            self._frame_icon_sel = _frame_sel
            if getattr(self,'_frame_circle_btn',None) is not None:
                self._frame_circle_btn.setIcon(self.shape_icon('円形', QColor('#000000') if _frame_sel=='円形' else self.palette().color(QPalette.ColorRole.WindowText)))
            if getattr(self,'_frame_heart_btn',None) is not None:
                self._frame_heart_btn.setIcon(self.shape_icon('ハート', QColor('#000000') if _frame_sel=='ハート' else self.palette().color(QPalette.ColorRole.WindowText)))
        if c.mode == 'erase_pen':
            d=max(4,min(1024,round(c.pen_w*4*c.zoom))); pm=QPixmap(d+2,d+2); pm.fill(Qt.GlobalColor.transparent)
            pp=QPainter(pm); pp.setPen(QPen(QColor('#000000'),2)); pp.drawEllipse(1,1,d,d); pp.setPen(QPen(QColor('#ffffff'),1)); pp.drawEllipse(2,2,d-2,d-2); pp.end()
            from PyQt6.QtGui import QCursor; c.setCursor(QCursor(pm))
        else:
            c.setCursor(Qt.CursorShape.CrossCursor if c.mode else
                        Qt.CursorShape.OpenHandCursor if c.can_pan() else Qt.CursorShape.ArrowCursor)
    def start_crop(self):
        self._frame_cancel()
        self.canvas.move_mode = False; self.canvas._move_from = None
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
        self._frame_cancel()
        was_move = getattr(self.canvas, 'move_mode', False)
        self.canvas.move_mode = False; self.canvas._move_from = None  # モード切替で移動を解除（文字の位置決めドラッグを効かせる）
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
        self.canvas.mode = None if self.canvas.mode == m and not was_move else m  # 移動中に同じ道具を押したら、解除してそのまま新しく描ける
        self.refresh_cursor()
        names = {'line':'直線','polyline':'折れ線','curve':'曲線','arrow':'片矢印','darrow':'両矢印','freehand':'フリーハンド','ellipse':'円形','triangle':'三角','rect':'四角','pentagon':'五角','star':'星','balloon':'吹き出し','heart':'ハート','fill':'枠線内塗りつぶし','fill_all':'枠線ごと塗りつぶし','crop':'切り取り','text':'文字','erase_part':'パーツ','erase_pen':'修正ペン'}
        self.statusBar().showMessage(f'モード: {names.get(self.canvas.mode, "なし")}')
        if hasattr(self, 'pkg'):
            m = self.canvas.mode
            draw = m in ('line','polyline','curve','arrow','darrow','freehand','ellipse','triangle','rect','pentagon','star','balloon','heart')
            self.pkg_style.setEnabled(draw); self.pkg_width.setEnabled(draw or m=='erase_pen')
            self.pkg_color.setEnabled(draw or m in ('fill','fill_all')); self.pkg_angle.setEnabled(draw)
            self.pkg_alpha.setEnabled(m in ('fill','fill_all')); self.pkg_wave.setEnabled(m in ('polyline','curve'))
            self.pkg_move_btn.setEnabled(draw)
            if self.canvas.mode: self.pkg.show()  # 閉じるのは「閉じる」ボタンか×だけ
    def pkg_move(self):
        if self.canvas.last_draw and self.canvas.pix:
            self.canvas.move_mode = True; self.statusBar().showMessage('ドラッグで移動できます')
        else:
            self.canvas.move_mode = False; self.canvas._move_from = None
            self.statusBar().showMessage('移動できるものがありません（描いた直後に押してください）')
    def eventFilter(self, obj, e):
        if e.type() in (QEvent.Type.DragEnter, QEvent.Type.DragMove) and hasattr(e,'mimeData') and e.mimeData().hasUrls(): e.acceptProposedAction(); return True
        if e.type() == QEvent.Type.Drop: self.dropEvent(e); return True
        if obj is getattr(self, 'pkg', None) and e.type() == QEvent.Type.Close:
            self.canvas.move_mode = False; self.canvas._move_from = None
        return super().eventFilter(obj, e)
    def pkg_confirm(self):
        if getattr(self, '_frame_pending', None):
            self._frame_confirm(); return
        self._frame_state = None
        self.canvas.sync_drawn_shape()
        self.canvas.last_draw=None; self.canvas.last_fill=None; self.canvas.move_mode=False; self.canvas._move_from=None
        self.statusBar().showMessage('確定しました')
    def pick_pkg_angle(self):
        c = self.canvas; ld = c.last_draw
        can = bool(ld and c.pix and ld[0].size() == c.pix.size()
                    )
        orig_pix = QPixmap(c.pix) if can else None; orig_dirty = self.dirty
        def redraw(angle):
            if not can: return
            base, a, b, mode, _old, color, style, was_fill, was_fc = ld[:9]
            pix = c.render_draw(base, a, b, mode, angle, color, style, was_fill, was_fc,
                                pen_w=c.stored_pen_w(),
                                fill_all=len(ld) > 13 and ld[13],
                                free_pts=ld[9] if len(ld) > 9 else None,
                                wave=(ld[10], ld[11]) if len(ld) > 11 else None)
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
        c.pending_text = (text, s0, a0); c.preview_text = (text, s0); c.preview_angle = a0; c.start = c.text_pos; c.update()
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
        pix = c.render_draw(base, a, b, mode, angle, color, style, was_fill, was_fill_color,
                            pen_w=c.stored_pen_w(),
                            fill_all=len(c.last_draw) > 13 and c.last_draw[13],
                            free_pts=c.last_draw[9] if len(c.last_draw) > 9 else None,
                            wave=(c.last_draw[10], c.last_draw[11]) if len(c.last_draw) > 11 else None)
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
        _fst = getattr(self, '_frame_state', None); orig_frame_w = _fst['w'] if _fst else None
        self.canvas.erase_preview = self.canvas.mode=='erase_pen'; self.canvas.update()
        if self.canvas.erase_preview:
            # 盤面中央の丸がダイアログに隠れないよう、左上へ寄せる
            QTimer.singleShot(0, lambda: dlg.move(self.x()+40, self.y()+80))
        def apply_w(v):
            self.canvas.pen_w = v; self.refresh_cursor()
            if getattr(self, '_frame_state', None):
                self._frame_state['w'] = v; self._frame_border_on = v > 0; self._frame_toggle_refresh()
                if getattr(self, '_frame_pending', None): self.canvas.update()
                else: self._frame_redraw()
                return
            if self.canvas.mode in ('erase_pen','erase_part'): self.canvas.update(); return
            c = self.canvas
            if c.last_draw and c.pix and c.last_draw[0].size() == c.pix.size():
                base, a, b, mode, angle, color, style, was_fill, was_fill_color = c.last_draw[:9]
                pix = c.render_draw(base, a, b, mode, angle, color, style, was_fill, was_fill_color,
                                    pen_w=v,
                                    fill_all=len(c.last_draw) > 13 and c.last_draw[13],
                                    free_pts=c.last_draw[9] if len(c.last_draw) > 9 else None,
                                    wave=(c.last_draw[10], c.last_draw[11]) if len(c.last_draw) > 11 else None)
                c.last_draw = tuple(c.last_draw[:12]) + (v,) + tuple(c.last_draw[13:])  # 太さ変更自体は直前に描いたものへ反映し、保存も更新する
                c.set_pix(pix); self.dirty = True
        slider.valueChanged.connect(spin.setValue); spin.valueChanged.connect(slider.setValue); spin.valueChanged.connect(apply_w)
        accepted = dlg.exec() == QDialog.DialogCode.Accepted
        self.canvas.erase_preview=False; self.canvas.update()
        if not accepted:
            apply_w(orig_w); self.dirty = orig_dirty
            if orig_frame_w is not None and getattr(self, '_frame_state', None):
                self._frame_state['w'] = orig_frame_w; self._frame_border_on = orig_frame_w > 0; self._frame_toggle_refresh()
                if getattr(self, '_frame_pending', None): self.canvas.update()
                else: self._frame_redraw()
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
            pen = QPen(color, c.eff_width(c.stored_pen_w()), style); pen.setCapStyle(Qt.PenCapStyle.RoundCap); p.setPen(pen)
            if angle: p.translate(a.x(), a.y()); p.rotate(angle); p.translate(-a.x(), -a.y())
            old_mode = c.mode; c.mode = mode; c.draw_shape(p, a, b, c.head_len(c.stored_pen_w())); c.mode = old_mode; p.end()
            c.set_pix(pix); c.update(); self.dirty = True
            c.last_draw = tuple(c.last_draw[:10]) + (c.wave_width, c.wave_pitch) + tuple(c.last_draw[12:])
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
            fill_all = len(c.last_draw) > 13 and c.last_draw[13]
            c.last_draw = (base, a, b, mode, angle, color, style, was_fill, QColor(fc)) + tuple(c.last_draw[9:])
            pix = c.render_draw(base, a, b, mode, angle, color, style, was_fill, QColor(fc),
                                pen_w=c.stored_pen_w(), fill_all=fill_all)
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
            if getattr(self, '_frame_state', None):
                self._frame_state['color'] = QColor(c)
                if getattr(self, '_frame_pending', None): self.canvas.update()
                else: self._frame_redraw()
                return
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
    def _frame_path(self, kind, w, h, inset):
        # 縁取りが画像の外へはみ出して半分消えないよう、線の中心を内側へ寄せる
        x0, y0, x1, y1 = inset, inset, w - inset, h - inset
        path = QPainterPath()
        if kind == 'circle':
            path.addEllipse(x0, y0, x1 - x0, y1 - y0)
        elif kind == 'heart':
            return heart_path(x0, y0, x1 - x0, y1 - y0)
        else:
            path.addRect(x0, y0, x1 - x0, y1 - y0)
        return path
    def _frame_render(self, st):
        src, w, h = st['src'], st['src'].width(), st['src'].height()
        out = QPixmap(w, h); out.fill(Qt.GlobalColor.transparent)
        qp = QPainter(out); qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        qp.setClipPath(self._frame_path(st['kind'], w, h, 0))
        qp.drawPixmap(0, 0, src); qp.setClipping(False)
        bw = st['w']
        if bw<=0: qp.end(); return out
        pen = QPen(st['color'], bw); pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        qp.setPen(pen); qp.setBrush(Qt.BrushStyle.NoBrush)
        qp.drawPath(self._frame_path(st['kind'], w, h, bw / 2))
        qp.end(); return out
    def _frame_redraw(self):
        st = getattr(self, '_frame_state', None)
        if not st or not st.get('src'): return
        self.canvas.set_pix(self._frame_render(st))
        self.canvas.base_pix = QPixmap(self.canvas.pix)
        self.dirty = True
    def _frame_toggle_refresh(self):
        btn = getattr(self, '_frame_toggle_btn', None)
        if btn is not None:
            on=getattr(self,'_frame_border_on',True); btn.setText('枠線')
            pm=QPixmap(144,72); pm.fill(Qt.GlobalColor.transparent); pp=QPainter(pm); pp.setRenderHint(QPainter.RenderHint.Antialiasing)
            pp.setBrush(QColor(255,255,255) if on else QColor(0,0,0)); pp.setPen(QPen(QColor(0,0,0),6))
            pp.drawRoundedRect(4,4,136,64,32,32)
            pp.setBrush(QColor(0,0,0) if on else QColor(255,255,255)); pp.setPen(Qt.PenStyle.NoPen)
            pp.drawEllipse(78 if on else 10,10,52,52)
            pp.setPen(QColor(0,0,0) if on else QColor(255,255,255)); f=pp.font(); f.setBold(True); f.setPixelSize(30); pp.setFont(f)
            pp.drawText(QRect(8 if on else 66,4,62,64),Qt.AlignmentFlag.AlignCenter,'ON' if on else 'OFF'); pp.end()
            btn.setIcon(QIcon(pm)); btn.setIconSize(QSize(36,18))
    def _frame_cancel(self):
        # 確定前のフォトフレーム選択を取り消す（画像自体はまだ変えていない）
        if getattr(self, '_frame_pending', None):
            self._frame_pending = None; self._frame_state = None
            c = self.canvas
            if c.mode == 'crop': c.mode = None
            c.crop_rect = None; c._crop_drag = None; c._crop_move = None; c.start = None; c.cur = None
            c.update(); self.refresh_cursor()
        else:
            self._frame_state = None
    def _photo_frame(self, kind):
        pix = self.canvas.pix
        if self.video.isVisible() or not pix or pix.isNull():
            self.statusBar().showMessage('先に画像を開いてください'); return
        if self.canvas.pending_text:
            self.statusBar().showMessage('文字を確定するか、調整画面の「やめる」を押してください'); return
        asp = 4 / 3 if kind == '43' else 1.0
        c = self.canvas
        prev = c.crop_rect if getattr(self, '_frame_pending', None) else None
        c.move_mode = False; c._move_from = None; c.crop_aspect = asp; c.mode = 'crop'
        if prev is not None and prev.width() >= 10:
            # 種類を変えても、調整した中心と大きさをできるだけ保つ
            w = prev.width(); h = int(round(w / asp))
            if h > pix.height(): h = pix.height(); w = int(round(h * asp))
            if w > pix.width(): w = pix.width(); h = int(round(w / asp))
            cx, cy = prev.center().x(), prev.center().y()
            left = max(0, min(cx - w // 2, pix.width() - w)); top = max(0, min(cy - h // 2, pix.height() - h))
            c.crop_rect = QRect(left, top, w, h)
        else:
            c.crop_rect = c.crop_initial()
        c.start = c.crop_rect.topLeft(); c.cur = c.crop_rect.bottomRight()
        st = getattr(self, '_frame_state', None)
        if not (st and getattr(self, '_frame_pending', None)):
            st = {'kind': kind, 'src': None,
                  'w': max(2, c.pen_w) if getattr(self, '_frame_border_on', True) else 0,
                  'color': QColor(c.pen_color)}
        st['kind'] = kind
        self._frame_state = st; self._frame_pending = kind
        self._frame_toggle_refresh(); self.refresh_cursor(); c.update()
        if hasattr(self, 'pkg'):
            self.pkg_style.setEnabled(False); self.pkg_width.setEnabled(True)
            self.pkg_color.setEnabled(True); self.pkg_angle.setEnabled(False)
            self.pkg_alpha.setEnabled(False); self.pkg_wave.setEnabled(False)
            self.pkg_move_btn.setEnabled(False); self.pkg.show()
        self.statusBar().showMessage('辺や角をドラッグでサイズ変更、内側をドラッグで移動。描画設定の太さ・色と枠線ON/OFFを調整し、OKかダブルクリックで確定、Escで取消')
    def _frame_confirm(self):
        c = self.canvas; st = getattr(self, '_frame_state', None)
        if not (getattr(self, '_frame_pending', None) and st and c.pix and c.crop_rect):
            if getattr(self, '_frame_pending', None):
                self._frame_pending = None; self._frame_state = None; self.refresh_cursor()
            return
        r = c.crop_rect.intersected(c.pix.rect())
        if r.width() < 10 or r.height() < 10:
            self.statusBar().showMessage('枠が小さすぎます。もう少し大きくしてください'); return
        st = dict(st); st['src'] = c.pix.copy(r)
        self._frame_pending = None
        c.drawn_shapes = []
        self.set_image_pix(self._frame_render(st))  # 戻すで元の画像へ戻せる
        c.base_pix = QPixmap(c.pix)
        self._frame_state = st; self._frame_toggle_refresh()
        self.refresh_cursor()
        self.statusBar().showMessage('フォトフレームを確定しました。枠線は太さ・色・ON/OFFでまだ調整でき、OKで終了します')
    def _frame_border(self, on):
        self._frame_border_on = bool(on); self._frame_toggle_refresh()
        st = getattr(self, '_frame_state', None)
        if st:
            st['w'] = max(2, self.canvas.pen_w) if on else 0
            if getattr(self, '_frame_pending', None): self.canvas.update()
            else: self._frame_redraw()
    def _print(self):
        if getattr(self, '_frame_pending', None):
            self.statusBar().showMessage('フォトフレームをOKかダブルクリックで確定してから印刷してください'); return
        if self.video.isVisible() or not self.canvas.pix or self.canvas.pix.isNull():
            self.statusBar().showMessage('印刷できる画像がありません'); return
        from PyQt6.QtPrintSupport import QPrinter, QPrintDialog
        pr = QPrinter()
        if QPrintDialog(pr, self).exec():
            rect = pr.pageRect(QPrinter.Unit.DevicePixel).toRect()
            scaled = self.canvas.pix.scaled(rect.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation)
            qp = QPainter(pr)
            qp.drawPixmap(rect.x() + (rect.width() - scaled.width()) // 2,
                          rect.y() + (rect.height() - scaled.height()) // 2, scaled)
            qp.end()
    def _to_pdf(self):
        if getattr(self, '_frame_pending', None):
            self.statusBar().showMessage('フォトフレームをOKかダブルクリックで確定してからPDF化してください'); return
        if self.video.isVisible() or not self.canvas.pix or self.canvas.pix.isNull():
            self.statusBar().showMessage('PDF化できる画像がありません'); return
        from PyQt6.QtGui import QPdfWriter, QPageSize
        out, _ = QFileDialog.getSaveFileName(self, 'PDF化', '', 'PDF (*.pdf)')
        if not out: return
        if not out.lower().endswith('.pdf'): out += '.pdf'
        # 文書・PDFを開いている時は、その全ページをPDFにする（今の1枚だけにしない）
        pages = getattr(self, '_doc_pages', None)
        writer = QPdfWriter(out); writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        qp = QPainter(writer)
        for i, page_path in enumerate(pages or [None]):
            if i: writer.newPage()
            pix = QPixmap(str(page_path)) if page_path else self.canvas.pix
            rect = writer.pageLayout().paintRectPixels(writer.resolution())
            scaled = pix.scaled(rect.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            qp.drawPixmap(rect.x() + (rect.width() - scaled.width()) // 2,
                          rect.y() + (rect.height() - scaled.height()) // 2, scaled)
        qp.end()
        self.statusBar().showMessage('PDFに保存しました')
    def open_file(self):
        filt = '画像・動画・文書 (' + ' '.join('*' + e for e in sorted(IMG | VID | ARC | {'.pdf','.docx','.xlsx'})) + ');;すべてのファイル (*.*)'
        path, _ = QFileDialog.getOpenFileName(self, '開く', '', filt)
        if path: self.load(Path(path))
    def _doc_lines(self, path):
        # Word/Excelを、段落・表・シートの順序と数字を保って行の並びにする
        lines = []
        if path.suffix.lower() == '.docx':
            import docx
            doc = docx.Document(str(path))
            body = doc.element.body
            from docx.table import Table
            from docx.text.paragraph import Paragraph
            for child in body.iterchildren():
                if child.tag.endswith('}p'):
                    t = Paragraph(child, doc).text.strip()
                    if t: lines.append(t)
                elif child.tag.endswith('}tbl'):
                    for row in Table(child, doc).rows:
                        cells = [c.text.strip().replace(chr(10), ' ') for c in row.cells]
                        if any(cells): lines.append(' | '.join(cells))
        else:
            import openpyxl
            wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
            for ws in wb.worksheets:
                lines.append(f'【{ws.title}】')
                for row in ws.iter_rows(values_only=True):
                    cells = ['' if v is None else str(v) for v in row]
                    while cells and not cells[-1]: cells.pop()
                    if any(cells): lines.append(' | '.join(cells))
            wb.close()
        return lines or ['（文字が見つかりませんでした）']
    def _render_doc_pages(self, path, td):
        # 行を折り返してページ画像にする（途中で切らず、全行を出す）
        from PyQt6.QtGui import QFontMetrics
        font = QFont('Yu Gothic UI', 22); fm = QFontMetrics(font)
        W, H, M, LH = 1200, 1600, 60, 34
        pages, img, qp, y = [], None, None, 0
        def new_page():
            nonlocal img, qp, y
            if qp: qp.end()
            img = QImage(W, H, QImage.Format.Format_RGB32); img.fill(QColor('#ffffff'))
            qp = QPainter(img); qp.setPen(QColor('#000000')); qp.setFont(font); y = M + LH
            pages.append(img)
        new_page()
        for line in self._doc_lines(path):
            wrapped = []
            cur = ''
            for ch in line:
                if fm.horizontalAdvance(cur + ch) > W - 2 * M and cur:
                    wrapped.append(cur); cur = ch
                else:
                    cur += ch
            wrapped.append(cur)
            for part in wrapped:
                if y > H - M: new_page()
                qp.drawText(M, y, part); y += LH
            y += 8
        if qp: qp.end()
        out = []
        for i, im in enumerate(pages):
            fp = td / f'{i:04d}.png'; im.save(str(fp)); out.append(fp)
        return out
    def load(self, path):
        if path.suffix.lower() in ARC | {'.pdf', '.docx', '.xlsx'}:
            if not self.confirm_discard(): return
            import zipfile, tempfile
            td = Path(tempfile.mkdtemp(prefix='narra-pm-'))
            try:
                if path.suffix.lower() in ARC:
                    with zipfile.ZipFile(path) as z:
                        names = sorted(n for n in z.namelist()
                                       if Path(n).suffix.lower() in IMG and not n.endswith('/'))
                        seen = {}
                        for n in names:
                            base = Path(n).name
                            if base in seen:  # 同名ファイルで上書きしない
                                base = f"{Path(base).stem}_{len(seen)}{Path(base).suffix}"
                            seen[base] = n
                            (td / base).write_bytes(z.read(n))
                    if not seen:
                        QMessageBox.warning(self, 'エラー', '書庫の中に画像が見つかりませんでした'); return
                    self._doc_pages = None; self._doc_src = path
                    self._load_folder(td, sorted(td.iterdir())[0])
                    self.setWindowTitle(f'Narra.Photo&Movie v{VERSION} - {path.name}')
                    return
                if path.suffix.lower() == '.pdf':
                    import fitz
                    pages = []
                    with fitz.open(path) as doc:
                        for i, page in enumerate(doc):
                            fp = td / f'{i:04d}.png'
                            page.get_pixmap(dpi=150).save(str(fp)); pages.append(fp)
                else:
                    pages = self._render_doc_pages(path, td)
            except Exception as e:
                QMessageBox.warning(self, 'エラー', f'開けませんでした: {path.name}')
                return
            if not pages:
                QMessageBox.warning(self, 'エラー', 'ページが見つかりませんでした'); return
            self._load_folder(td, pages[0])
            # 元の文書名を保ち、PDF化では全ページを使えるようにする
            self._doc_pages = pages; self._doc_src = path
            self.setWindowTitle(f'Narra.Photo&Movie v{VERSION} - {path.name}（{len(pages)}ページ、◀▶でページ移動）')
            return
        if path.suffix.lower() == '.lnk':  # ショートカットは実体を解決
            target = QFileInfo(str(path)).symLinkTarget()
            if target: path = Path(target)
        if not self.confirm_discard(): return
        self._doc_pages = None; self._doc_src = None
        self._load_folder(path.parent, path)
    def _load_folder(self, folder, path):
        self._frame_state = None
        self.files = sorted([p for p in folder.iterdir() if p.suffix.lower() in IMG | VID])
        self.idx = self.files.index(path) if path in self.files else -1
        self.show_file(path)
    def show_file(self, path):
        self._frame_pending = None; self._frame_state = None
        if self.canvas.pending_text:
            self.canvas.cancel_text()
            if getattr(self, '_text_ctl', None): self._text_ctl.accept()
        self.current = path; self.dirty = False; self.setWindowTitle(f'Narra.Photo&Movie v{VERSION} - {path.name}')
        if path.suffix.lower() in VID:
            self.canvas.hide(); self.video.show(); self.seek.show(); self.tabs.setCurrentIndex([self.tabs.tabText(i) for i in range(self.tabs.count())].index('動画')); self.vol_row.show()
            self.cut_segs=[]; self.cut_start=self.cut_end=None; self.seek.detail=None; self._detail_check=None; self._cut_refresh()
            self.seek.setRange(0,0); self.seek.setValue(0); self.player.stop()
            self.player.setSource(QUrl.fromLocalFile(str(path))); self.player.play()
        else:
            self.player.stop(); self.video.hide(); self.seek.hide(); self.vol_row.hide(); self.canvas.show()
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
            self.canvas.pan = QPoint(0, 0); self.undo_stack = []; self.canvas.last_draw = None; self.canvas.last_fill = None; self.canvas.move_mode = False; self.canvas._move_from = None; self.canvas.drawn_shapes = []
            self.canvas.mode = None; self.canvas.crop_rect = None; self.canvas.start = None; self.canvas.cur = None
            self.zoom_spin.blockSignals(True); self.zoom_spin.setValue(100); self.zoom_spin.blockSignals(False); self.refresh_cursor()
            self.canvas.set_pix(pix); self.canvas.base_pix = QPixmap(pix); self.fit_zoom()
    def move(self, d):
        if self.files and 0 <= self.idx + d < len(self.files) and self.confirm_discard():
            self.idx += d; self.show_file(self.files[self.idx])
    def set_image_pix(self, pix, keep_last=False, keep_fill=False):
        self._frame_pending = None; self._frame_state = None
        self.canvas.move_mode = False; self.canvas._move_from = None  # 読み込み後の描画・貼り付け・回転・切り取り・消去で移動を解除
        if not keep_last: self.canvas.last_draw = None
        if not keep_fill: self.canvas.last_fill = None  # 古い塗りを透過率で蘇らせない
        self.canvas.crop_rect = None; self.canvas._crop_drag = None; self.canvas._crop_move = None
        if self.canvas.mode == 'crop':
            self.canvas.mode = None; self.canvas.start = None; self.canvas.cur = None; self.refresh_cursor()
        if self.canvas.pix:
            self.undo_stack.append((QPixmap(self.canvas.pix), self.dirty, QPixmap(self.canvas.base_pix) if getattr(self.canvas,'base_pix',None) else None))
            del self.undo_stack[:-20]  # 戻せるのは直近20回まで（メモリ対策）
        self.canvas.set_pix(pix); self.dirty = True
    def erase_all(self):
        c=self.canvas
        if c.pix and getattr(c,'base_pix',None) and c.base_pix.size()==c.pix.size():
            c.drawn_shapes = []
            self.set_image_pix(QPixmap(c.base_pix)); self.statusBar().showMessage('描画をすべて消しました')
        else:
            self.statusBar().showMessage('この画像では消去できません（元画像がありません）')
    def copy_image(self):
        if getattr(self, '_frame_pending', None):
            self.statusBar().showMessage('フォトフレームをOKかダブルクリックで確定してからコピーしてください'); return
        # 動画表示中は前の画像が残っているので、コピーせず知らせる
        if self.video.isVisible() or not self.canvas.pix or self.canvas.pix.isNull():
            self.statusBar().showMessage('コピーできる画像がありません'); return
        QApplication.clipboard().setPixmap(self.canvas.pix)
        self.statusBar().showMessage('画像をコピーしました')
    def delete_file(self):
        if not getattr(self, 'current', None):
            self.statusBar().showMessage('削除できるファイルがありません'); return
        if getattr(self, '_doc_src', None):
            self.statusBar().showMessage('文書・書庫を開いている間は削除できません（元のファイルはそのままです）'); return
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
            self.current = None; self._frame_pending = None; self._frame_state = None; self.video.hide(); self.seek.hide(); self.vol_row.hide(); self.canvas.show()
            self.canvas.set_pix(QPixmap()); self.canvas.base_pix=None; self.canvas.move_mode=False; self.canvas._move_from=None; self.setWindowTitle(f'Narra.Photo&Movie v{VERSION}')
        self.statusBar().showMessage('ゴミ箱へ移しました')
    def undo(self):
        if self.undo_stack:
            pix, was_dirty, base_pix = self.undo_stack.pop()
            self._frame_pending = None; self._frame_state = None
            self.canvas.crop_rect = None; self.canvas._crop_drag = None; self.canvas._crop_move = None
            if self.canvas.mode == 'crop': self.canvas.mode = None; self.canvas.start = None; self.canvas.cur = None
            self.canvas.last_draw = None; self.canvas.last_fill = None; self.canvas.drawn_shapes = []
            self.canvas.move_mode = False; self.canvas._move_from = None
            self.canvas.base_pix = QPixmap(base_pix) if base_pix else None  # 元画像も一緒に復元（消去が効く状態に戻す）
            self.canvas.set_pix(pix); self.dirty = was_dirty
            self.statusBar().showMessage('編集を1つ戻しました')
        else:
            self.statusBar().showMessage('戻せる編集がありません（編集した直後に押してください）')
    def rotate(self):
        if self.canvas.pix:
            self.canvas.drawn_shapes = []
            base=getattr(self.canvas,'base_pix',None)
            rotated_base=base.transformed(QTransform().rotate(90), Qt.TransformationMode.SmoothTransformation) if base and base.size()==self.canvas.pix.size() else None
            self.set_image_pix(self.canvas.pix.transformed(QTransform().rotate(90), Qt.TransformationMode.SmoothTransformation))  # 戻す用に回転前の元画像を積んでから差し替える
            if rotated_base is not None: self.canvas.base_pix=rotated_base
    def save(self):
        if getattr(self, '_frame_pending', None):
            self.statusBar().showMessage('フォトフレームをOKかダブルクリックで確定してから保存してください'); return
        if getattr(self, '_doc_src', None):
            QMessageBox.information(self, '保存', '文書・書庫の中身は元のファイルへ上書き保存できません。「名前を付けて保存」でPNGかJPEGとして保存してください。元のファイルは変更されません。')
            self.save_as(); return
        if self.current and self.canvas.pix and self.current.suffix.lower() in RAW | {'.heic', '.heif', '.avif'}:
            QMessageBox.information(self, '保存', 'この形式は元のファイルへ上書き保存できません。「名前を付けて保存」でPNGかJPEGとして保存してください。元のファイルは変更されません。')
            self.save_as(); return
        if self.current and self.canvas.pix and self.current.suffix.lower() in IMG:
            if self.canvas.pix.save(str(self.current)):
                self.dirty = False; self.undo_stack = [(px, True, bp) for px, _, bp in self.undo_stack]; self.statusBar().showMessage('保存しました')
            else:
                QMessageBox.warning(self, 'エラー',
                    'この形式では上書き保存できませんでした。「名前を付けて保存」でPNGかJPEGを選んでください。')
    def save_as(self):
        if getattr(self, '_frame_pending', None):
            self.statusBar().showMessage('フォトフレームをOKかダブルクリックで確定してから保存してください'); return
        if not self.canvas.pix: return
        path, _ = QFileDialog.getSaveFileName(self, '名前を付けて保存', '', 'PNG (*.png);;JPEG (*.jpg)')
        if path:
            if not Path(path).suffix: path += '.png'
            if self.canvas.pix.save(path):
                self.dirty = False; self.undo_stack = [(px, True, bp) for px, _, bp in self.undo_stack]; self.statusBar().showMessage('保存しました')
            else:
                QMessageBox.warning(self, 'エラー', '保存できませんでした')
    def toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState: self.player.pause()
        else: self.player.play()
    def _fmt(self, ms): return f'{ms//60000}:{(ms//1000)%60:02d}'
    def _cut_check(self):
        pos = self.player.position()
        if getattr(self.seek,'detail',None) and getattr(self,'_detail_check',None) is not None:
            old=self._detail_check
            lo=max([int(a*1000) for a,b,u in self.cut_segs if int(b*1000)==old] or [0])
            hi=min([int(b*1000) for a,b,u in self.cut_segs if int(a*1000)==old] or [self.player.duration() or pos])
            if any(int(a*1000)==old or int(b*1000)==old for a,b,u in self.cut_segs):
                pos=max(lo+1,min(hi-1,pos)) if hi-lo>2 else old
                for i,(a,b,u) in enumerate(self.cut_segs):
                    if int(b*1000)==old: self.cut_segs[i]=(a,pos/1000,u)
                    if int(a*1000)==old: self.cut_segs[i]=(pos/1000,b,u)
                self._detail_check=pos; self.seek.detail=(max(0,pos-5000),pos+5000); self._cut_refresh(); return
            self.seek.detail=None; self._detail_check=None
        for i,(a,b,u) in enumerate(self.cut_segs):
            if a*1000<pos<b*1000:
                self.cut_segs[i:i+1]=[(a,pos/1000,u),(pos/1000,b,u)]; self._cut_refresh(); return
        prev = int(self.cut_segs[-1][1]*1000) if self.cut_segs else 0
        if pos>prev: self.cut_segs.append((prev/1000,pos/1000,True))
        else: self.statusBar().showMessage('チェックは前のチェックより後の位置で押してください'); return
        self.cut_start=pos; self.cut_end=None; self._cut_refresh()
    def _toggle_seg(self,i):
        if i<len(self.cut_segs):
            a,b,u=self.cut_segs[i]; self.cut_segs[i]=(a,b,not u)
        else:
            dur=self.player.duration()/1000; prev=self.cut_segs[-1][1] if self.cut_segs else 0
            if dur>prev: self.cut_segs.append((prev,dur,False))
        self._cut_refresh()
    def _frame(self,d):
        self.player.pause(); pos=max(0,self.player.position()+d*33); self.player.setPosition(pos); self.seek.setValue(pos)
    def _detail(self,c):
        if self.seek.detail and getattr(self,'_detail_check',None)==c:
            self.seek.detail=None; self._detail_check=None
        else:
            self._detail_check=c; self.seek.detail=(max(0,c-5000), c+5000)
        self.seek.update()
    def _cut_mark(self, start):
        if start: self.cut_start = self.player.position()
        else: self.cut_end = self.player.position()
        self._cut_refresh()
    def _cut_refresh(self):
        a = self._fmt(self.cut_start) if self.cut_start is not None else '-'
        b = self._fmt(self.cut_end) if self.cut_end is not None else '-'
        segs = '、'.join(f'{self._fmt(int(x*1000))}-{self._fmt(int(y*1000))}({"使用" if u else "不要"})' for x,y,u in self.cut_segs)
        dur=self.player.duration()/1000; prev=self.cut_segs[-1][1] if self.cut_segs else 0; tail=[(prev,dur,True)] if dur>prev+0.05 else []
        self.cut_label.setText(f'チェック {b}　範囲: {segs or "なし"}' + ('、最後まで(使用)' if tail else '')); self.seek.segs=self.cut_segs+tail; self.seek.checks=[int(y*1000) for x,y,u in self.cut_segs]+([self.cut_end] if self.cut_end else []); self.seek.update()
    def _cut_add(self, use=True):
        pos=self.player.position()/1000
        for i,(a,b,u) in enumerate(self.cut_segs):
            if a<=pos<=b: self.cut_segs[i]=(a,b,use); self._cut_refresh(); return
        dur=self.player.duration()/1000; prev=self.cut_segs[-1][1] if self.cut_segs else 0
        if prev<pos<=dur: self.cut_segs.append((prev,dur,use)); self._cut_refresh(); return
        QMessageBox.information(self,'動画カット','先にチェックで範囲を作ってください')
    def _cut_undo(self):
        if self.cut_segs:
            self.cut_segs.pop(); self.cut_start=None; self.cut_end=None; self.seek.detail=None; self._detail_check=None
        self._cut_refresh()
    def _cut_save(self):
        dur=self.player.duration()/1000; prev=self.cut_segs[-1][1] if self.cut_segs else 0
        segs=[(a,b) for a,b,u in self.cut_segs if u] + ([(prev,dur)] if dur>prev+0.05 else [])
        if not segs: QMessageBox.information(self,'動画カット','使用する範囲を決めてください'); return
        self.cut_video(segs)
    def cut_video(self, segs=None):
        if not self.current or self.current.suffix.lower() not in VID:
            QMessageBox.information(self, '動画カット', '動画を開いてください'); return
        if not segs: return
        if any(a < 0 or b <= a for a, b in segs):
            QMessageBox.warning(self, 'エラー', '区間は「開始<終了」で入力してください'); return
        if getattr(self, '_cut_saving', False) is True:
            QMessageBox.information(self, '動画カット', '今、保存中です'); return
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            QMessageBox.warning(self, 'エラー',
                'ffmpeg が見つかりません。Narra.PM.exe と同じフォルダに ffmpeg.exe を置いてください。'); return
        out, _ = QFileDialog.getSaveFileName(self, '保存先', '', 'MP4 (*.mp4)')
        if not out: return
        if not out.lower().endswith('.mp4'): out += '.mp4'
        src = str(self.current)
        try:
            same = os.path.samefile(src, out)
        except OSError:
            same = os.path.abspath(src).lower() == os.path.abspath(out).lower()
        if same:
            QMessageBox.warning(self, 'エラー', '元の動画と同じ名前には保存できません。別の名前を選んでください'); return
        # まず一時ファイルへ書き、完成してから本来の名前へ移す。
        # 途中で止めても、既にあったファイルや元の動画を壊さないため。
        tmp = out + '.part.mp4'
        total = sum(b - a for a, b in segs)
        kw = {'creationflags': subprocess.CREATE_NO_WINDOW} if sys.platform == 'win32' else {}
        # 音声があるか先に確かめる（無い動画で失敗してから丸ごとやり直さないため）
        try:
            probe = subprocess.run([ffmpeg, '-hide_banner', '-i', src],
                                   capture_output=True, timeout=30, **kw)
            with_audio = b'Audio:' in probe.stderr
        except Exception:
            with_audio = True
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
        cmd = [ffmpeg, '-y', '-hide_banner', '-nostats', '-progress', 'pipe:1',
               '-i', src, '-filter_complex', fc] + maps + \
              ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18',
               '-c:a', 'aac', '-movflags', '+faststart', '-f', 'mp4', tmp]
        self.player.pause()
        state = {'done': False, 'rc': None, 'err': '', 'pos': 0.0, 'cancel': False, 'proc': None}
        def work():
            errf = tempfile.TemporaryFile()
            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errf, **kw)
                state['proc'] = proc
                if state['cancel']: proc.terminate()
                for line in proc.stdout:
                    if line.startswith(b'out_time_ms='):
                        try: state['pos'] = int(line.split(b'=', 1)[1]) / 1e6
                        except ValueError: pass
                state['rc'] = proc.wait()
            except Exception as e:
                state['rc'] = -1; state['err'] = str(e)
            finally:
                try:
                    errf.seek(0); state['err'] = errf.read().decode(errors='ignore')[-500:]
                    errf.close()
                except Exception: pass
                state['done'] = True
        dlg = QProgressDialog('動画を保存しています…', '中止', 0, 100, self)
        dlg.setWindowTitle('動画カット'); dlg.setMinimumDuration(0)
        dlg.setAutoClose(False); dlg.setAutoReset(False); dlg.setValue(0)
        def cancel():
            state['cancel'] = True
            proc = state.get('proc')
            if proc and proc.poll() is None:
                try: proc.terminate()
                except Exception: pass
            dlg.setLabelText('中止しています…')
        dlg.canceled.connect(cancel)
        self._cut_saving = True
        started = time.time()
        timer = QTimer(self); self._cut_timer = timer
        def tick():
            if not state['done']:
                pct = min(99, int(state['pos'] / total * 100)) if total > 0 else 0
                dlg.setValue(pct)
                dlg.setLabelText(f'動画を保存しています… {pct}%（{int(time.time()-started)}秒）')
                return
            timer.stop(); self._cut_saving = False; dlg.close()
            ok = (not state['cancel'] and state['rc'] == 0
                  and os.path.isfile(tmp) and os.path.getsize(tmp) > 1024)
            if ok:
                # 完成ファイルが実際に読めるか（長さが取れるか）確かめてから移す
                try:
                    chk = subprocess.run([ffmpeg, '-hide_banner', '-i', tmp],
                                         capture_output=True, timeout=30, **kw)
                    ok = b'Duration:' in chk.stderr and b'Video:' in chk.stderr
                except Exception:
                    ok = False
            if ok:
                try:
                    os.replace(tmp, out)
                    QMessageBox.information(self, '完了', '動画を保存しました')
                    return
                except OSError as e:
                    state['err'] = str(e)
            try:
                if os.path.isfile(tmp): os.remove(tmp)
            except OSError: pass
            if state['cancel']:
                QMessageBox.information(self, '動画カット', '保存を中止しました')
            else:
                QMessageBox.warning(self, 'エラー',
                    '保存できませんでした。元のファイルはそのままです。\n' + (state['err'] or ''))
        timer.timeout.connect(tick); timer.start(300)
        threading.Thread(target=work, daemon=True).start()
        dlg.exec()
    def paste_clipboard(self):
        img = QApplication.clipboard().image()
        if img.isNull():
            self.statusBar().showMessage('クリップボードに画像がありません'); return
        if not self.confirm_discard(): return
        if self.canvas.pending_text:
            self.canvas.cancel_text()
            if getattr(self, '_text_ctl', None): self._text_ctl.accept()
        self.player.stop(); self.canvas.show(); self.video.hide(); self.seek.hide(); self.vol_row.hide()
        self.current = None; self.files = []; self.idx = -1; self.undo_stack = []
        self._doc_pages = None; self._doc_src = None; self._frame_pending = None; self._frame_state = None
        self.canvas.mode = None; self.canvas.crop_rect = None; self.canvas.start = None; self.canvas.cur = None; self.canvas.zoom = 1.0; self.canvas.pan = QPoint(0, 0); self.canvas.last_draw = None; self.canvas.last_fill = None; self.canvas.move_mode = False; self.canvas._move_from = None; self.canvas.drawn_shapes = []
        self.zoom_spin.blockSignals(True); self.zoom_spin.setValue(100); self.zoom_spin.blockSignals(False)
        self.canvas.set_pix(QPixmap.fromImage(img)); self.canvas.base_pix=QPixmap.fromImage(img); self.dirty = True; self.fit_zoom(); self.refresh_cursor()
        self.setWindowTitle(f'Narra.Photo&Movie v{VERSION} - 貼り付け画像')
        self.statusBar().showMessage('貼り付けました。保存は「名前を付けて保存」からどうぞ')
    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self.canvas.mode == 'crop':
            was_frame = bool(getattr(self, '_frame_pending', None))
            self._frame_cancel()
            self.canvas.crop_rect = None; self.canvas.mode = None
            self.canvas.start = None; self.canvas.cur = None; self.canvas._crop_drag = None; self.canvas._crop_move = None
            self.canvas.update(); self.refresh_cursor(); self.statusBar().showMessage('フォトフレームをやめました' if was_frame else '切り取りをやめました')
        elif e.modifiers() & Qt.KeyboardModifier.ControlModifier and e.key() == Qt.Key.Key_Z: self.undo()
        elif e.modifiers() & Qt.KeyboardModifier.ControlModifier and e.key() == Qt.Key.Key_V: self.paste_clipboard()
        elif e.key() == Qt.Key.Key_Left: self.move(-1)
        elif e.key() == Qt.Key.Key_Right: self.move(1)
        elif e.key() == Qt.Key.Key_Space: self.toggle_play()
        else: super().keyPressEvent(e)

if __name__ == '__main__':
    if sys.platform == 'win32':
        # タスクバーのアイコンが古いショートカット側に引っ張られて汎用アイコンに
        # ならないよう、このアプリ自身のIDをWindowsに名乗る（窓を作る前に）。
        try:
            import ctypes; ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Narra.PhotoMovie')
        except Exception: pass
    app = QApplication(sys.argv)
    win = Main(); win.setWindowOpacity(0); win.show(); QTimer.singleShot(400, lambda: win.setWindowOpacity(1)); app.processEvents()
    if len(sys.argv) > 1: win.load(Path(sys.argv[1]))
    sys.exit(app.exec())
