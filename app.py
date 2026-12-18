"""Narra.Photo&Movie (Narra.PM) - simple photo/movie viewer & light editor."""
import math, os, shutil, subprocess, sys
from pathlib import Path
from PyQt6.QtCore import Qt, QRect, QPoint, QUrl, QFileInfo, QTimer
from PyQt6.QtGui import QPixmap, QPainter, QPen, QColor, QFont, QImage, QImageReader, QTransform, QAction, QPolygon, QPainterPath
from PyQt6.QtWidgets import (QApplication, QMainWindow, QLabel, QFileDialog, QToolBar,
    QMessageBox, QInputDialog, QColorDialog, QSlider, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QDialog, QSpinBox, QDialogButtonBox, QPlainTextEdit, QLabel as _QL)
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
from PyQt6.QtMultimediaWidgets import QVideoWidget

VERSION = '0.1.12'
RAW = {'.cr2','.cr3','.nef','.arw','.dng','.orf','.rw2','.raf','.pef','.srw','.x3f','.erf','.kdc','.mrw','.nrw','.rwl','.iiq','.3fr','.fff'}
IMG = {'.jpg','.jpeg','.png','.bmp','.gif','.webp','.tif','.tiff','.heic','.heif','.avif','.ico','.ppm','.pgm','.pbm','.pnm','.tga','.dds','.jp2','.j2k','.jpf','.jpx','.pcx','.sgi','.xbm','.xpm'} | RAW
VID = {'.mp4','.mkv','.mov','.avi','.webm','.wmv','.m4v'}

def find_ffmpeg():
    # Narra.TV for Win と同じ順: exeと同じフォルダ → ffmpegフォルダ → PATH
    base = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).parent
    for cand in (base / 'ffmpeg.exe', base / 'ffmpeg' / 'ffmpeg.exe', base / 'ffmpeg'):
        if cand.is_file(): return str(cand)
    return shutil.which('ffmpeg')

class Canvas(QLabel):
    def __init__(self, win):
        super().__init__(); self.win = win
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet('background:#111;color:#fff')
        self.pix = None; self.pm = None; self.mode = None; self.start = None; self.cur = None
        self.pen_color = QColor('#ff0000'); self.pen_w = 3; self.pen_style = Qt.PenStyle.SolidLine; self.zoom = 1.0
        self.pan = QPoint(0, 0); self._pan_from = None; self.shape_angle = 0; self.fill = False; self.fill_color = QColor('#ffff00')
        self.text_size = None; self.text_angle = 0; self.preview_angle = None; self.preview_text = None; self.pending_text = None; self.mouse_img = None; self.text_pos = None; self._text_drag = None; self.last_draw = None; self.crop_rect = None; self._crop_drag = None; self._crop_move = None; self.crop_aspect = None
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
            self.start = None; self.cur = None; self.win.set_image_pix(self.pix.copy(r)); self.win.refresh_cursor()
            self.win.statusBar().showMessage('切り取りました')
    def flood_fill(self, pt):
        base_pix = QPixmap(self.pix)
        img = self.pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        if not img.rect().contains(pt): return
        target = img.pixelColor(pt); fill = QColor(self.fill_color)
        if fill.alpha() <= 0:
            self.win.statusBar().showMessage('透過率が100%（透明）のため塗れません。「透過率」で下げてください'); return
        if target == fill:
            self.win.statusBar().showMessage('すでに同じ色です'); return
        # 1ピクセルずつの探索だと大きい写真で固まるため、行単位（スキャンライン）で塗る
        w, h, bpl = img.width(), img.height(), img.bytesPerLine()
        ptr = img.bits(); ptr.setsize(img.sizeInBytes()); data = memoryview(ptr)
        tb, tg, tr = target.blue(), target.green(), target.red()
        fb = bytes((fill.blue(), fill.green(), fill.red(), 255)); alpha = fill.alpha()
        seen = bytearray(w * h); stack = [(pt.x(), pt.y())]
        bx0 = bx1 = pt.x(); by0 = by1 = pt.y()
        while stack:
            x, y = stack.pop(); row = y * bpl; srow = y * w
            if seen[srow + x]: continue
            o = row + x * 4
            if abs(data[o]-tb) > 30 or abs(data[o+1]-tg) > 30 or abs(data[o+2]-tr) > 30: continue
            x0 = x
            while x0 > 0 and not seen[srow + x0 - 1]:
                o = row + (x0 - 1) * 4
                if abs(data[o]-tb) > 30 or abs(data[o+1]-tg) > 30 or abs(data[o+2]-tr) > 30: break
                x0 -= 1
            x1 = x
            while x1 < w - 1 and not seen[srow + x1 + 1]:
                o = row + (x1 + 1) * 4
                if abs(data[o]-tb) > 30 or abs(data[o+1]-tg) > 30 or abs(data[o+2]-tr) > 30: break
                x1 += 1
            n = x1 - x0 + 1
            seen[srow + x0:srow + x1 + 1] = b'\x01' * n
            bx0 = min(bx0, x0); bx1 = max(bx1, x1); by0 = min(by0, y); by1 = max(by1, y)
            if alpha >= 255:
                data[row + x0 * 4:row + (x1 + 1) * 4] = fb * n
            else:
                for xx in range(x0, x1 + 1):
                    o = row + xx * 4
                    data[o] = (fill.blue()*alpha + data[o]*(255-alpha))//255
                    data[o+1] = (fill.green()*alpha + data[o+1]*(255-alpha))//255
                    data[o+2] = (fill.red()*alpha + data[o+2]*(255-alpha))//255
                    data[o+3] = 255
            for yy in (y - 1, y + 1):
                if 0 <= yy < h:
                    r2 = yy * bpl; s2 = yy * w; xx = x0
                    while xx <= x1:
                        if not seen[s2 + xx]:
                            o = r2 + xx * 4
                            if abs(data[o]-tb) <= 30 and abs(data[o+1]-tg) <= 30 and abs(data[o+2]-tr) <= 30:
                                stack.append((xx, yy)); xx += 1
                                while xx <= x1 and not seen[s2 + xx]:
                                    o = r2 + xx * 4
                                    if abs(data[o]-tb) > 30 or abs(data[o+1]-tg) > 30 or abs(data[o+2]-tr) > 30: break
                                    xx += 1
                                continue
                        xx += 1
        # 線で囲まれた内側を塗った場合、内側の文字など色の違う部分は同色の
        # 探索では届かずに残り、透過率0%でも透けて見えてしまう。塗れた範囲に
        # 囲まれた「穴」も同じ塗り方で埋める。塗れた範囲が画像の端に触れて
        # いる場合（空や背景を塗った場合など）は、囲まれた内側ではないので
        # 穴埋めはしない。
        if bx0 > 0 and by0 > 0 and bx1 < w - 1 and by1 < h - 1:
            bw = bx1 - bx0 + 1
            outside = bytearray(bw * (by1 - by0 + 1))
            stack = ([(x, by0) for x in range(bx0, bx1 + 1)]
                     + [(x, by1) for x in range(bx0, bx1 + 1)]
                     + [(bx0, y) for y in range(by0, by1 + 1)]
                     + [(bx1, y) for y in range(by0, by1 + 1)])
            while stack:
                x, y = stack.pop(); srow = y * w; orow = (y - by0) * bw
                if seen[srow + x] or outside[orow + x - bx0]: continue
                x0 = x
                while x0 > bx0 and not seen[srow + x0 - 1] and not outside[orow + x0 - 1 - bx0]:
                    x0 -= 1
                x1 = x
                while x1 < bx1 and not seen[srow + x1 + 1] and not outside[orow + x1 + 1 - bx0]:
                    x1 += 1
                outside[orow + x0 - bx0:orow + x1 - bx0 + 1] = b'\x01' * (x1 - x0 + 1)
                for yy in (y - 1, y + 1):
                    if by0 <= yy <= by1:
                        r2 = yy * w; o2 = (yy - by0) * bw; xx = x0
                        while xx <= x1:
                            if not seen[r2 + xx] and not outside[o2 + xx - bx0]:
                                stack.append((xx, yy)); xx += 1
                                while xx <= x1 and not seen[r2 + xx] and not outside[o2 + xx - bx0]:
                                    xx += 1
                                continue
                            xx += 1
            for y in range(by0, by1 + 1):
                row = y * bpl; srow = y * w; orow = (y - by0) * bw; x = bx0
                while x <= bx1:
                    if seen[srow + x] or outside[orow + x - bx0]:
                        x += 1; continue
                    x0 = x
                    while x <= bx1 and not seen[srow + x] and not outside[orow + x - bx0]:
                        seen[srow + x] = 1; x += 1
                    if alpha >= 255:
                        data[row + x0 * 4:row + x * 4] = fb * (x - x0)
                    else:
                        for xx in range(x0, x):
                            o = row + xx * 4
                            data[o] = (fill.blue()*alpha + data[o]*(255-alpha))//255
                            data[o+1] = (fill.green()*alpha + data[o+1]*(255-alpha))//255
                            data[o+2] = (fill.red()*alpha + data[o+2]*(255-alpha))//255
                            data[o+3] = 255
        # 境界のぼやけたピクセルも塗る（最初の塗りで縁が透けて見える対策）
        dil = bytearray(seen)
        for y in range(h):
            for x in range(w):
                if seen[y*w+x]:
                    for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
                        nx,ny=x+dx,y+dy
                        if 0<=nx<w and 0<=ny<h: dil[ny*w+nx]=1
        seen = dil
        img2 = base_pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        ptr2 = img2.bits(); ptr2.setsize(img2.sizeInBytes()); d2 = memoryview(ptr2)
        for i,m in enumerate(seen):
            if m:
                o=(i//w)*bpl+(i%w)*4
                d2[o]=(fill.blue()*alpha+d2[o]*(255-alpha))//255
                d2[o+1]=(fill.green()*alpha+d2[o+1]*(255-alpha))//255
                d2[o+2]=(fill.red()*alpha+d2[o+2]*(255-alpha))//255; d2[o+3]=255
        img = img2
        self.last_fill = (base_pix, bytes(seen), QColor(fill))
        self.win.set_image_pix(QPixmap.fromImage(img))
        self.win.statusBar().showMessage('塗りつぶしました（「戻す」で戻せます）')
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
        if self.mode and self.start is not None:
            self.cur = self._to_img(e.position().toPoint()); self.update()
        elif self._pan_from is not None:
            pos, pan0 = self._pan_from
            self.pan = pan0 + (e.position().toPoint() - pos); self._clamp_pan(); self.update()
    def mouseReleaseEvent(self, e):
        if self._text_drag is not None:
            self._text_drag = None; return
        if self._pan_from is not None:
            self._pan_from = None; self.win.refresh_cursor(); return
        if not (self.mode and self.start is not None and self.pix): return
        end = self._to_img(e.position().toPoint())
        if self.mode == 'crop':
            self._crop_drag = None; self._crop_move = None; self.setCursor(Qt.CursorShape.CrossCursor); return
        elif self.mode in ('line','arrow','darrow','ellipse','rect','star','balloon'):
            angle = 0
            if self.mode in ('ellipse','rect','star','balloon'):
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
            self.draw_shape(p, self.start, end, self.head_len()); p.end()
            self.last_draw = (QPixmap(self.pix), QPoint(self.start), QPoint(end), self.mode, angle, QColor(self.pen_color), self.pen_style, self.fill, QColor(self.fill_color))
            self.win.set_image_pix(pix, keep_last=True); QTimer.singleShot(0, self.win.pick_width)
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
    def ask_angle(self, title, initial):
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
        return max(15, min(self.pix.width(), self.pix.height()) // 30) if self.pix else 20
    def draw_shape(self, p, a, b, head):
        r = QRect(a, b).normalized()
        if getattr(self, 'fill', False) and self.mode in ('ellipse','rect','star','balloon'):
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
                    ha = ang + math.pi + sgn * 0.45
                    p.drawLine(pt, QPoint(int(pt.x() + head * math.cos(ha)), int(pt.y() + head * math.sin(ha))))
        elif self.mode == 'ellipse':
            p.drawEllipse(r)
        elif self.mode == 'rect':
            p.drawRect(r)
        elif self.mode == 'star':
            cx, cy = r.center().x(), r.center().y()
            R = max(r.width(), r.height()) / 2
            pts = []
            for i in range(10):
                rad = R if i % 2 == 0 else R * 0.45
                ang = -math.pi / 2 + i * math.pi / 5
                pts.append(QPoint(int(cx + rad * math.cos(ang)), int(cy + rad * math.sin(ang))))
            p.drawPolygon(QPolygon(pts))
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
            if self.mode in ('crop','line','arrow','darrow','ellipse','rect','star','balloon') and self.start is not None and self.cur is not None and self.pix:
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
                    self.draw_shape(p, a, b, max(8, round(self.head_len()*sx)))
            if self.preview_text and self.start is not None and self.pix:
                sx = self.pm.width()/self.pix.width(); sy = self.pm.height()/self.pix.height()
                ox, oy = self._origin()
                text, size = self.preview_text
                p.setPen(self.pen_color); p.setFont(QFont('Yu Gothic UI', max(1, round(size*sx)), QFont.Weight.Bold))
                p.translate(int(ox+self.start.x()*sx), int(oy+self.start.y()*sy)); p.rotate(self.preview_angle or 0)
                diag = int((self.pix.width() + self.pix.height()) * sx)
                [p.drawText(0, int((i+1)*p.font().pointSize()*1.15), line) for i, line in enumerate(text.splitlines())]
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
        tb = QToolBar(); self.addToolBar(tb); tb.setMovable(False)
        for label, fn in [('開く', self.open_file), ('貼り付け', self.paste_clipboard), ('前の画像', lambda: self.move(-1)), ('次の画像', lambda: self.move(1)), ('戻す', self.undo),
                          ('回転', self.rotate), ('切り取り', self.start_crop),
                          ('線', lambda: self.set_mode('line')), ('文字', lambda: self.set_mode('text')), ('片矢印', lambda: self.set_mode('arrow')), ('両矢印', lambda: self.set_mode('darrow')), ('円', lambda: self.set_mode('ellipse')), ('四角', lambda: self.set_mode('rect')), ('星', lambda: self.set_mode('star')), ('吹き出し', lambda: self.set_mode('balloon')),
                          ('色', self.pick_color), ('塗りつぶし', lambda: self.set_mode('fill')), ('塗り色', self.pick_fill_color), ('透過率', self.pick_alpha), ('線種', self.pick_style), ('太さ', self.pick_width), ('全体表示', lambda: self.set_zoom(0)), ('保存', self.save), ('名前を付けて保存', self.save_as),
                          ('再生/停止', self.toggle_play), ('動画カット', self.cut_video)]:
            if label == '色':  # ここから2段目（右端の「…」に隠れないように）
                self.addToolBarBreak(); tb = QToolBar(); self.addToolBar(tb); tb.setMovable(False)
            a = QAction(label, self); a.triggered.connect(fn); tb.addAction(a)
            if label == '図形の塗り':
                a.setCheckable(True); self.fill_action = a
        zoom_w = QWidget(); zl = QHBoxLayout(zoom_w); zl.setContentsMargins(4, 0, 4, 0); zl.setSpacing(2)
        self.zoom_spin = QSpinBox(); self.zoom_spin.setRange(1, 9999); self.zoom_spin.setSingleStep(25); self.zoom_spin.setValue(100); self.zoom_spin.setSuffix('%'); self.zoom_spin.setKeyboardTracking(False)
        self.zoom_spin.valueChanged.connect(lambda v: self.set_zoom_abs(v/100))
        zl.addWidget(self.zoom_spin)
        self.statusBar().addPermanentWidget(zoom_w)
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
    def refresh_cursor(self):
        c = self.canvas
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
            ctl = QDialog(self); ctl.setWindowTitle('文字の調整'); ctl.setModal(False)
            cl = QVBoxLayout(ctl)
            for label, lo, hi, val, suffix, fn in [
                ('大きさ', 8, 500, c.text_size, ' px', lambda v: self._float_text(size=v)),
                ('角度', -180, 180, -c.text_angle, ' 度', lambda v: self._float_text(angle=-v))]:
                row = QHBoxLayout(); sl = QSlider(Qt.Orientation.Horizontal); sl.setRange(lo, hi); sl.setValue(val)
                sp = QSpinBox(); sp.setRange(lo, hi); sp.setValue(val); sp.setSuffix(suffix)
                sl.valueChanged.connect(sp.setValue); sp.valueChanged.connect(sl.setValue); sp.valueChanged.connect(fn)
                row.addWidget(_QL(label)); row.addWidget(sl, 1); row.addWidget(sp); cl.addLayout(row)
            btn_row = QHBoxLayout()
            ok_btn = QPushButton('この位置で確定'); ok_btn.clicked.connect(lambda: (c.confirm_text(), ctl.accept()))
            ng_btn = QPushButton('やめる'); ng_btn.clicked.connect(ctl.reject)
            btn_row.addWidget(ok_btn); btn_row.addWidget(ng_btn); cl.addLayout(btn_row)
            ctl.rejected.connect(c.cancel_text)
            ctl.show(); self._text_ctl = ctl
            self.statusBar().showMessage('ドラッグで移動し、大きさ・角度を調整して確定してください')
            return
        self.canvas.mode = None if self.canvas.mode == m else m
        self.refresh_cursor()
        names = {'line':'線','arrow':'片矢印','darrow':'両矢印','ellipse':'円','rect':'四角','star':'星','balloon':'吹き出し','fill':'塗りつぶし','crop':'切り取り','text':'文字'}
        self.statusBar().showMessage(f'モード: {names.get(self.canvas.mode, "なし")}')
    def _float_text(self, size=None, angle=None):
        c = self.canvas
        if not c.pending_text: return
        text, s0, a0 = c.pending_text
        if size is not None: s0 = size; c.text_size = size
        if angle is not None: a0 = angle; c.text_angle = angle
        c.pending_text = (text, s0, a0); c.preview_text = (text, s0); c.preview_angle = a0; c.update()
    def pick_style(self):
        items = ['実線','破線','点線','一点鎖線']
        cur = [Qt.PenStyle.SolidLine, Qt.PenStyle.DashLine, Qt.PenStyle.DotLine, Qt.PenStyle.DashDotLine].index(self.canvas.pen_style)
        item, ok = QInputDialog.getItem(self, '線種', '線種を選択', items, cur, False)
        if ok:
            self.canvas.pen_style = [Qt.PenStyle.SolidLine, Qt.PenStyle.DashLine, Qt.PenStyle.DotLine, Qt.PenStyle.DashDotLine][items.index(item)]
    def pick_width(self):
        dlg = QDialog(self); dlg.setWindowTitle('線の太さ')
        lay = QVBoxLayout(dlg); row = QHBoxLayout()
        slider = QSlider(Qt.Orientation.Horizontal); slider.setRange(1, 50); slider.setValue(self.canvas.pen_w)
        spin = QSpinBox(); spin.setRange(1, 50); spin.setValue(self.canvas.pen_w); spin.setSuffix(' px')
        row.addWidget(slider, 1); row.addWidget(spin); lay.addLayout(row)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        lay.addWidget(btns); btns.accepted.connect(dlg.accept); btns.rejected.connect(dlg.reject)
        orig_w = self.canvas.pen_w; orig_dirty = self.dirty
        def apply_w(v):
            self.canvas.pen_w = v
            c = self.canvas
            if c.last_draw and c.pix and c.last_draw[0].size() == c.pix.size():
                base, a, b, mode, angle, color, style, was_fill, was_fill_color = c.last_draw
                pix = QPixmap(base); p = QPainter(pix)
                pen = QPen(color, c.eff_width(), style); pen.setCapStyle(Qt.PenCapStyle.RoundCap); p.setPen(pen)
                if angle:
                    ctr = QRect(a, b).normalized().center(); p.translate(ctr.x(), ctr.y()); p.rotate(angle); p.translate(-ctr.x(), -ctr.y())
                old_mode, old_fill, old_fc = c.mode, c.fill, c.fill_color
                c.mode = mode; c.fill = was_fill; c.fill_color = was_fill_color; c.draw_shape(p, a, b, c.head_len())
                c.mode = old_mode; c.fill = old_fill; c.fill_color = old_fc; p.end()
                c.set_pix(pix); self.dirty = True
        slider.valueChanged.connect(spin.setValue); spin.valueChanged.connect(slider.setValue); spin.valueChanged.connect(apply_w)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            apply_w(orig_w); self.dirty = orig_dirty
    def fit_zoom(self):
        c = self.canvas
        if c.pix and c.width() > 0:
            c.zoom = min(c.width()/c.pix.width(), c.height()/c.pix.height(), 1.0)
            c.pan = QPoint(0, 0); c.update_view()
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
    def toggle_fill(self):
        self.canvas.fill = self.fill_action.isChecked()
        self.statusBar().showMessage('図形の塗り: ' + ('ON（円・四角・星・吹き出しの中も塗ります）' if self.canvas.fill else 'OFF'))
    def pick_fill_color(self):
        old_alpha = self.canvas.fill_color.alpha()
        c = QColorDialog.getColor(self.canvas.fill_color, self)
        if c.isValid():
            c.setAlpha(old_alpha)  # 色を選び直しても透過率は保つ
            self.canvas.fill_color = c; self.canvas.fill = False
            self.statusBar().showMessage(f'塗り色を選びました（透過率{100 - round(old_alpha/255*100)}%）')
    def pick_alpha(self):
        # スライダーを動かすと、直前に描いた図形の塗りにもその場で反映する（太さ調整と同じ要領）
        dlg = QDialog(self); dlg.setWindowTitle('透過率')
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel('透過率（0%=しっかり塗る 〜 100%=透明）'))
        row = QHBoxLayout(); slider = QSlider(Qt.Orientation.Horizontal); slider.setRange(0, 100)
        spin = QSpinBox(); spin.setRange(0, 100); spin.setSuffix(' %')
        orig_alpha = self.canvas.fill_color.alpha(); orig_dirty = self.dirty
        orig_v = 100 - round(orig_alpha/255*100)
        slider.setValue(orig_v); spin.setValue(orig_v)
        row.addWidget(slider, 1); row.addWidget(spin); lay.addLayout(row)
        preview = QLabel(); preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview.setMinimumHeight(44); lay.addWidget(preview)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        lay.addWidget(btns); btns.accepted.connect(dlg.accept); btns.rejected.connect(dlg.reject)
        def set_preview(fc):
            pm = QPixmap(420, 44); pm.fill(QColor('#ffffff')); pp = QPainter(pm)
            pp.setPen(QColor('#000000')); pp.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, '下の元画像（この文字）が透けて見えます')
            pp.fillRect(pm.rect(), fc); pp.setPen(QColor('#888888')); pp.drawRect(pm.rect().adjusted(0,0,-1,-1)); pp.end()
            preview.setPixmap(pm)
        orig_last = self.canvas.last_draw
        def redraw_last(was_fill, fc):
            c = self.canvas
            if not (c.last_draw and c.pix and c.last_draw[0].size() == c.pix.size() and c.last_draw[3] in ('ellipse','rect','star','balloon')):
                return
            base, a, b, mode, angle, color, style, _wf, _wfc = c.last_draw
            c.last_draw = (base, a, b, mode, angle, color, style, was_fill, QColor(fc))
            pix = QPixmap(base); p = QPainter(pix)
            pen = QPen(color, c.eff_width(), style); pen.setCapStyle(Qt.PenCapStyle.RoundCap); p.setPen(pen)
            if angle:
                ctr = QRect(a, b).normalized().center(); p.translate(ctr.x(), ctr.y()); p.rotate(angle); p.translate(-ctr.x(), -ctr.y())
            old_mode, old_fill, old_fc = c.mode, c.fill, c.fill_color
            c.mode = mode; c.fill = was_fill; c.fill_color = QColor(fc); c.draw_shape(p, a, b, c.head_len())
            c.mode = old_mode; c.fill = old_fill; c.fill_color = old_fc; p.end()
            c.set_pix(pix)
        def apply_v(v):
            c = self.canvas
            fc = QColor(c.fill_color); fc.setAlpha(255 if v == 0 else round(255*(100-v)/100)); c.fill_color = fc
            set_preview(fc)
            if getattr(c, 'last_fill', None):
                base, mask, col = c.last_fill; col = QColor(col); col.setAlpha(fc.alpha())
                img = base.toImage().convertToFormat(QImage.Format.Format_ARGB32)
                w, h, bpl = img.width(), img.height(), img.bytesPerLine()
                ptr = img.bits(); ptr.setsize(img.sizeInBytes()); data = memoryview(ptr); a = col.alpha()
                for i, m in enumerate(mask):
                    if m:
                        o = (i // w) * bpl + (i % w) * 4
                        data[o] = (col.blue()*a + data[o]*(255-a))//255
                        data[o+1] = (col.green()*a + data[o+1]*(255-a))//255
                        data[o+2] = (col.red()*a + data[o+2]*(255-a))//255; data[o+3] = 255
                c.last_fill = (base, mask, col); c.set_pix(QPixmap.fromImage(img)); self.dirty = True
            c.update()
        slider.valueChanged.connect(spin.setValue); spin.valueChanged.connect(slider.setValue); spin.valueChanged.connect(apply_v)
        fc0 = self.canvas.fill_color
        set_preview(fc0)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.statusBar().showMessage(f'透過率を{spin.value()}%にしました（0%=しっかり塗る）')
        else:
            fc = QColor(self.canvas.fill_color); fc.setAlpha(orig_alpha); self.canvas.fill_color = fc
            if orig_last and orig_last[3] in ('ellipse','rect','star','balloon'):
                self.canvas.last_draw = orig_last
                redraw_last(orig_last[7], orig_last[8])
            self.dirty = orig_dirty; self.canvas.update()
    def pick_color(self):
        c = QColorDialog.getColor(self.canvas.pen_color, self)
        if c.isValid(): self.canvas.pen_color = c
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
            self.canvas.pan = QPoint(0, 0); self.undo_stack = []; self.canvas.last_draw = None
            self.canvas.mode = None; self.canvas.crop_rect = None; self.canvas.start = None; self.canvas.cur = None
            self.zoom_spin.blockSignals(True); self.zoom_spin.setValue(100); self.zoom_spin.blockSignals(False); self.refresh_cursor()
            self.canvas.set_pix(pix); self.fit_zoom()
    def move(self, d):
        if self.files and 0 <= self.idx + d < len(self.files) and self.confirm_discard():
            self.idx += d; self.show_file(self.files[self.idx])
    def set_image_pix(self, pix, keep_last=False):
        if not keep_last: self.canvas.last_draw = None
        self.canvas.crop_rect = None; self.canvas._crop_drag = None; self.canvas._crop_move = None
        if self.canvas.mode == 'crop':
            self.canvas.mode = None; self.canvas.start = None; self.canvas.cur = None; self.refresh_cursor()
        if self.canvas.pix:
            self.undo_stack.append((QPixmap(self.canvas.pix), self.dirty))
            del self.undo_stack[:-20]  # 戻せるのは直近20回まで（メモリ対策）
        self.canvas.set_pix(pix); self.dirty = True
    def undo(self):
        if self.undo_stack:
            pix, was_dirty = self.undo_stack.pop()
            self.canvas.last_draw = None
            self.canvas.set_pix(pix); self.dirty = was_dirty
            self.statusBar().showMessage('編集を1つ戻しました')
        else:
            self.statusBar().showMessage('戻せる編集がありません（編集した直後に押してください）')
    def rotate(self):
        if self.canvas.pix:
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
        self.canvas.mode = None; self.canvas.crop_rect = None; self.canvas.start = None; self.canvas.cur = None; self.canvas.zoom = 1.0; self.canvas.pan = QPoint(0, 0); self.canvas.last_draw = None
        self.zoom_spin.blockSignals(True); self.zoom_spin.setValue(100); self.zoom_spin.blockSignals(False)
        self.canvas.set_pix(QPixmap.fromImage(img)); self.dirty = True; self.fit_zoom(); self.refresh_cursor()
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
