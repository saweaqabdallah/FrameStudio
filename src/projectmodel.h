#pragma once

#include <QString>
#include <QJsonObject>
#include <QJsonArray>
#include <QList>

struct MediaItem {
    QString path;
    QString type;
};

class ProjectModel {
public:
    QString name = QStringLiteral("Untitled Project");
    QList<MediaItem> media;

    QJsonObject toJson() const;
    bool fromJson(const QJsonObject &object, QString *error = nullptr);
    bool save(const QString &filePath, QString *error = nullptr) const;
    bool load(const QString &filePath, QString *error = nullptr);
};
