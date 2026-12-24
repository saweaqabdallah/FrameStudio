#pragma once

#include "projectmodel.h"
#include <QMainWindow>

class QListWidget;
class QVideoWidget;
class QMediaPlayer;
class QSlider;
class QLabel;

class MainWindow : public QMainWindow {
    Q_OBJECT
public:
    explicit MainWindow(QWidget *parent = nullptr);

private slots:
    void newProject();
    void openProject();
    void saveProject();
    void importMedia();
    void togglePlayback();
    void updatePosition(qint64 position);
    void seek(int value);

private:
    void createActions();
    void refreshMediaList();
    bool saveToPath(const QString &path);

    ProjectModel project_;
    QString projectPath_;
    QListWidget *mediaList_ = nullptr;
    QVideoWidget *videoWidget_ = nullptr;
    QMediaPlayer *player_ = nullptr;
    QSlider *positionSlider_ = nullptr;
    QLabel *statusLabel_ = nullptr;
};
