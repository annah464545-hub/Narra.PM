"""Narra.Photo&Movie (Narra.PM) - simple photo/movie viewer & light editor."""
import os, subprocess, sys
from pathlib import Path
from PyQt6.QtCore import Qt, QRect, QPoint, QUrl
from PyQt6.QtGui import QPixmap, QPainter, QPen, QColor, QFont, QImage, QAction
from PyQt6.QtWidgets import (QApplication, QMainWindow, QLabel, QFileDialog, QToolBar,
    QMessageBox, QInputDialog, QColorDialog, QSlider, QWidget, QVBoxLayout, QHBoxLayout, QPushButton)
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
from PyQt6.QtMultimediaWidgets import QVideoWidget

IMG = {'.jpg','.jpeg','.png','.bmp','.gif','.webp','.tif','.tiff'}
VID = {'.mp4','.mkv','.mov','.avi','.webm','.wmv','.m4v'}

class Canvas(QLabel):
    def __init__(self, win):
        super().__init__(); self.win = win
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet('background:#111;color:#fff')
        self.pix = None; self.mode = None; self.start = None; self.cur = None
        self.pen_color = QColor('#ff0000'); self.pen_w = 3
    def set_pix(self, pix):
        self.pix = pix; self.update_view()
    def update_view(self):
        if self.pix:
            self.setPixmap(self.pix.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))
    def resizeEvent(self, e): super().resizeEvent(e); self.update_view()
    def _to_img(self, p):
        if not self.pix: return p
        pm = self.pixmap()
        if not pm: return p
        ox = (self.width()-pm.width())//2; oy = (self.height()-pm.height())//2
        x = (p.x()-ox) * self.pix.width() / max(pm.width(),1)
        y = (p.y()-oy) * self.pix.height() / max(pm.height(),1)
        return QPoint(int(x), int(y))
    def mousePressEvent(self, e):
        if self.mode and self.pix:
            self.start = self._to_img(e.position().toPoint()); self.cur = self.start
    def mouseMoveEvent(self, e):
        if self.mode and self.start is not None:
            self.cur = self._to_img(e.position().toPoint()); self.update()
    def mouseReleaseEvent(self, e):
        if not (self.mode and self.start is not None and self.pix): return
        end = self._to_img(e.position().toPoint())
        if self.mode == 'crop':
            r = QRect(self.start, end).normalized().intersected(self.pix.rect())
            if r.width() > 5 and r.height() > 5:
                self.win.set_image_pix(self.pix.copy(r))
        elif self.mode == 'line':
            pix = QPixmap(self.pix); p = QPainter(pix)
            p.setPen(QPen(self.pen_color, self.pen_w)); p.drawLine(self.start, end); p.end()
            self.win.set_image_pix(pix)
        elif self.mode == 'text':
            text, ok = QInputDialog.getText(self, 'テキスト', '文字を入力')
            if ok and text:
                pix = QPixmap(self.pix); p = QPainter(pix)
                p.setPen(self.pen_color); p.setFont(QFont('Yu Gothic UI', 32, QFont.Weight.Bold))
                p.drawText(self.start, text); p.end(); self.win.set_image_pix(pix)
        self.start = None; self.cur = None; self.update()
    def paintEvent(self, e):
        super().paintEvent(e)
        if self.mode == 'crop' and self.start is not None and self.cur is not None and self.pix:
            pm = self.pixmap()
            if pm:
                ox = (self.width()-pm.width())//2; oy = (self.height()-pm.height())//2
                sx = pm.width()/self.pix.width(); sy = pm.height()/self.pix.height()
                r = QRect(int(ox+self.start.x()*sx), int(oy+self.start.y()*sy),
                          int((self.cur.x()-self.start.x())*sx), int((self.cur.y()-self.start.y())*sy)).normalized()
                p = QPainter(self); p.setPen(QPen(QColor('#1953E3'), 2)); p.drawRect(r); p.end()

class Main(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('Narra.Photo&Movie'); self.resize(1100, 750)
        self.files = []; self.idx = -1; self.current = None; self.dirty = False
        self.canvas = Canvas(self)
        self.video = QVideoWidget(); self.video.hide()
        self.player = QMediaPlayer(); self.audio = QAudioOutput(); self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.seek = QSlider(Qt.Orientation.Horizontal); self.seek.hide()
        self.player.positionChanged.connect(lambda p: self.seek.setValue(p))
        self.player.durationChanged.connect(lambda d: self.seek.setRange(0, d))
        self.seek.sliderMoved.connect(self.player.setPosition)
        central = QWidget(); lay = QVBoxLayout(central)
        lay.addWidget(self.canvas, 1); lay.addWidget(self.video, 1); lay.addWidget(self.seek)
        self.setCentralWidget(central)
        tb = QToolBar(); self.addToolBar(tb)
        for label, fn in [('開く', self.open_file), ('◀', lambda: self.move(-1)), ('▶', lambda: self.move(1)),
                          ('回転', self.rotate), ('切り取り', lambda: self.set_mode('crop')),
                          ('線', lambda: self.set_mode('line')), ('文字', lambda: self.set_mode('text')),
                          ('色', self.pick_color), ('保存', self.save), ('名前を付けて保存', self.save_as),
                          ('再生/停止', self.toggle_play), ('動画カット', self.cut_video)]:
            a = QAction(label, self); a.triggered.connect(fn); tb.addAction(a)
        self.setAcceptDrops(True)
        self.statusBar().showMessage('ファイルを開いてください')
    def set_mode(self, m):
        self.canvas.mode = None if self.canvas.mode == m else m
        self.statusBar().showMessage(f'モード: {self.canvas.mode or "なし"}')
    def pick_color(self):
        c = QColorDialog.getColor(self.canvas.pen_color, self)
        if c.isValid(): self.canvas.pen_color = c
    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, '開く', '', '画像・動画 (*.jpg *.jpeg *.png *.bmp *.gif *.webp *.mp4 *.mkv *.mov *.avi *.webm)')
        if path: self.load(Path(path))
    def load(self, path):
        folder = path.parent
        self.files = sorted([p for p in folder.iterdir() if p.suffix.lower() in IMG|VID])
        self.idx = self.files.index(path) if path in self.files else -1
        self.show_file(path)
    def show_file(self, path):
        self.current = path; self.dirty = False; self.setWindowTitle(f'Narra.Photo&Movie - {path.name}')
        if path.suffix.lower() in VID:
            self.canvas.hide(); self.video.show(); self.seek.show()
            self.player.setSource(QUrl.fromLocalFile(str(path))); self.player.play()
        else:
            self.player.stop(); self.video.hide(); self.seek.hide(); self.canvas.show()
            pix = QPixmap(str(path))
            if pix.isNull(): QMessageBox.warning(self, 'エラー', '画像を開けませんでした'); return
            self.canvas.set_pix(pix)
    def move(self, d):
        if self.files and 0 <= self.idx + d < len(self.files):
            self.idx += d; self.show_file(self.files[self.idx])
    def set_image_pix(self, pix):
        self.canvas.set_pix(pix); self.dirty = True
    def rotate(self):
        if self.canvas.pix:
            self.set_image_pix(self.canvas.pix.transformed(__import__('PyQt6.QtGui', fromlist=['QTransform']).QTransform().rotate(90)))
    def save(self):
        if self.current and self.canvas.pix and self.current.suffix.lower() in IMG:
            self.canvas.pix.save(str(self.current)); self.dirty = False
            self.statusBar().showMessage('保存しました')
    def save_as(self):
        if not self.canvas.pix: return
        path, _ = QFileDialog.getSaveFileName(self, '名前を付けて保存', '', 'PNG (*.png);;JPEG (*.jpg)')
        if path: self.canvas.pix.save(path)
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
        out, _ = QFileDialog.getSaveFileName(self, '保存先', '', 'MP4 (*.mp4)')
        if not out: return
        filters = ''.join(f'[0:v]trim={a}:{b},setpts=PTS-STARTPTS[v{i}];[0:a]atrim={a}:{b},asetpts=PTS-STARTPTS[a{i}];'
                          for i, (a, b) in enumerate(segs))
        concat_in = ''.join(f'[v{i}][a{i}]' for i in range(len(segs)))
        fc = filters + f'{concat_in}concat=n={len(segs)}:v=1:a=1[outv][outa]'
        cmd = ['ffmpeg', '-y', '-i', str(self.current), '-filter_complex', fc,
               '-map', '[outv]', '-map', '[outa]', out]
        try:
            subprocess.run(cmd, check=True, capture_output=True)
            QMessageBox.information(self, '完了', '動画を保存しました')
        except FileNotFoundError:
            QMessageBox.warning(self, 'エラー', 'ffmpeg が見つかりません')
        except subprocess.CalledProcessError as e:
            QMessageBox.warning(self, 'エラー', e.stderr.decode(errors='ignore')[-500:])
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls(): e.acceptProposedAction()
    def dropEvent(self, e):
        urls = e.mimeData().urls()
        if urls: self.load(Path(urls[0].toLocalFile()))
    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Left: self.move(-1)
        elif e.key() == Qt.Key.Key_Right: self.move(1)
        elif e.key() == Qt.Key.Key_Space: self.toggle_play()
        else: super().keyPressEvent(e)

if __name__ == '__main__':
    app = QApplication(sys.argv)
    win = Main(); win.show()
    if len(sys.argv) > 1: win.load(Path(sys.argv[1]))
    sys.exit(app.exec())
