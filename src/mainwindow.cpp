#include "mainwindow.h"

#include <QAction>
#include <QFileDialog>
#include <QFileInfo>
#include <QHBoxLayout>
#include <QInputDialog>
#include <QKeySequence>
#include <QLabel>
#include <QListWidget>
#include <QMediaPlayer>
#include <QMenuBar>
#include <QMessageBox>
#include <QPushButton>
#include <QSlider>
#include <QSplitter>
#include <QStatusBar>
#include <QToolBar>
#include <QUrl>
#include <QVBoxLayout>
#include <QVideoWidget>

MainWindow::MainWindow(QWidget *parent) : QMainWindow(parent) {
    setWindowTitle(QStringLiteral("FrameStudio"));
    resize(1100, 700);
    player_ = new QMediaPlayer(this);
    videoWidget_ = new QVideoWidget(this);
    player_->setVideoOutput(videoWidget_);

    mediaList_ = new QListWidget(this);
    mediaList_->setMinimumWidth(220);
    connect(mediaList_, &QListWidget::itemDoubleClicked, this, [this](QListWidgetItem *item) {
        player_->setMedia(QUrl::fromLocalFile(item->data(Qt::UserRole).toString()));
        player_->play();
    });

    positionSlider_ = new QSlider(Qt::Horizontal, this);
    positionSlider_->setRange(0, 0);
    connect(positionSlider_, &QSlider::sliderMoved, this, &MainWindow::seek);
    connect(player_, &QMediaPlayer::durationChanged, this, [this](qint64 duration) {
        positionSlider_->setRange(0, static_cast<int>(duration));
    });
    connect(player_, &QMediaPlayer::positionChanged, this, &MainWindow::updatePosition);

    QPushButton *playButton = new QPushButton(tr("Play / Pause"), this);
    connect(playButton, &QPushButton::clicked, this, &MainWindow::togglePlayback);
    QVBoxLayout *previewLayout = new QVBoxLayout;
    previewLayout->addWidget(videoWidget_, 1);
    previewLayout->addWidget(positionSlider_);
    previewLayout->addWidget(playButton);
    QWidget *preview = new QWidget(this);
    preview->setLayout(previewLayout);

    QSplitter *splitter = new QSplitter(this);
    splitter->addWidget(mediaList_);
    splitter->addWidget(preview);
    splitter->setStretchFactor(1, 1);
    setCentralWidget(splitter);

    statusLabel_ = new QLabel(tr("Ready"), this);
    statusBar()->addPermanentWidget(statusLabel_);
    createActions();
}

void MainWindow::createActions() {
    QToolBar *toolbar = addToolBar(tr("Main"));
    QAction *newAction = toolbar->addAction(tr("New Project"), this, &MainWindow::newProject);
    newAction->setShortcut(QKeySequence::New);
    QAction *openAction = toolbar->addAction(tr("Open Project"), this, &MainWindow::openProject);
    openAction->setShortcut(QKeySequence::Open);
    QAction *saveAction = toolbar->addAction(tr("Save"), this, &MainWindow::saveProject);
    saveAction->setShortcut(QKeySequence::Save);
    toolbar->addAction(tr("Import Media"), this, &MainWindow::importMedia);
    QMenu *fileMenu = menuBar()->addMenu(tr("File"));
    fileMenu->addAction(newAction);
    fileMenu->addAction(openAction);
    fileMenu->addAction(saveAction);
    fileMenu->addSeparator();
    fileMenu->addAction(tr("Exit"), this, &QWidget::close);
}

void MainWindow::newProject() {
    project_ = ProjectModel();
    projectPath_.clear();
    refreshMediaList();
    statusLabel_->setText(tr("New project"));
}

void MainWindow::openProject() {
    const QString path = QFileDialog::getOpenFileName(this, tr("Open FrameStudio Project"), QString(), tr("FrameStudio Project (*.framestudio.json);;JSON (*.json)"));
    if (path.isEmpty()) return;
    QString error;
    if (!project_.load(path, &error)) {
        QMessageBox::warning(this, tr("Open failed"), error);
        return;
    }
    projectPath_ = path;
    refreshMediaList();
    statusLabel_->setText(tr("Opened %1").arg(QFileInfo(path).fileName()));
}

bool MainWindow::saveToPath(const QString &path) {
    QString error;
    if (!project_.save(path, &error)) {
        QMessageBox::warning(this, tr("Save failed"), error);
        return false;
    }
    projectPath_ = path;
    statusLabel_->setText(tr("Saved %1").arg(QFileInfo(path).fileName()));
    return true;
}

void MainWindow::saveProject() {
    if (projectPath_.isEmpty()) {
        projectPath_ = QFileDialog::getSaveFileName(this, tr("Save FrameStudio Project"), QStringLiteral("project.framestudio.json"), tr("FrameStudio Project (*.framestudio.json)"));
    }
    if (!projectPath_.isEmpty()) saveToPath(projectPath_);
}

void MainWindow::importMedia() {
    const QStringList paths = QFileDialog::getOpenFileNames(this, tr("Import Media"), QString(), tr("Media files (*.mp4 *.mkv *.avi *.mov *.webm *.wmv *.mp3 *.wav);;All files (*.*)"));
    for (const QString &path : paths) project_.media.append({path, QStringLiteral("media")});
    refreshMediaList();
}

void MainWindow::refreshMediaList() {
    mediaList_->clear();
    for (const MediaItem &item : project_.media) {
        QListWidgetItem *listItem = new QListWidgetItem(QFileInfo(item.path).fileName(), mediaList_);
        listItem->setToolTip(item.path);
        listItem->setData(Qt::UserRole, item.path);
    }
}

void MainWindow::togglePlayback() {
    if (player_->state() == QMediaPlayer::PlayingState) player_->pause();
    else if (!player_->media().isNull()) player_->play();
    else if (mediaList_->currentItem()) {
        player_->setMedia(QUrl::fromLocalFile(mediaList_->currentItem()->data(Qt::UserRole).toString()));
        player_->play();
    }
}

void MainWindow::updatePosition(qint64 position) {
    if (!positionSlider_->isSliderDown()) positionSlider_->setValue(static_cast<int>(position));
}

void MainWindow::seek(int value) { player_->setPosition(value); }
