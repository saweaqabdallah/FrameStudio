#include "projectmodel.h"

#include <QFile>
#include <QJsonDocument>
#include <QJsonValue>

QJsonObject ProjectModel::toJson() const {
    QJsonObject root;
    root.insert(QStringLiteral("format"), QStringLiteral("framestudio"));
    root.insert(QStringLiteral("version"), 1);

    QJsonObject project;
    project.insert(QStringLiteral("name"), name);
    project.insert(QStringLiteral("resolution"), QJsonArray{1920, 1080});
    project.insert(QStringLiteral("frame_rate"), 30.0);
    root.insert(QStringLiteral("project"), project);

    QJsonArray mediaArray;
    for (const MediaItem &item : media) {
        QJsonObject mediaObject;
        mediaObject.insert(QStringLiteral("path"), item.path);
        mediaObject.insert(QStringLiteral("type"), item.type);
        mediaArray.append(mediaObject);
    }
    root.insert(QStringLiteral("media"), mediaArray);
    root.insert(QStringLiteral("timeline"), QJsonObject{{QStringLiteral("video_tracks"), QJsonArray()},
                                                         {QStringLiteral("audio_tracks"), QJsonArray()},
                                                         {QStringLiteral("subtitle_tracks"), QJsonArray()}});
    root.insert(QStringLiteral("export"), QJsonObject());
    return root;
}

bool ProjectModel::fromJson(const QJsonObject &object, QString *error) {
    if (object.value(QStringLiteral("format")).toString() != QStringLiteral("framestudio")) {
        if (error) *error = QStringLiteral("This is not a FrameStudio project.");
        return false;
    }
    const QJsonObject project = object.value(QStringLiteral("project")).toObject();
    name = project.value(QStringLiteral("name")).toString(QStringLiteral("Untitled Project"));
    media.clear();
    const QJsonArray mediaArray = object.value(QStringLiteral("media")).toArray();
    for (const QJsonValue &value : mediaArray) {
        const QJsonObject item = value.toObject();
        if (!item.value(QStringLiteral("path")).isString()) continue;
        media.append({item.value(QStringLiteral("path")).toString(),
                      item.value(QStringLiteral("type")).toString(QStringLiteral("media"))});
    }
    return true;
}

bool ProjectModel::save(const QString &filePath, QString *error) const {
    QFile file(filePath);
    if (!file.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
        if (error) *error = file.errorString();
        return false;
    }
    file.write(QJsonDocument(toJson()).toJson(QJsonDocument::Indented));
    return true;
}

bool ProjectModel::load(const QString &filePath, QString *error) {
    QFile file(filePath);
    if (!file.open(QIODevice::ReadOnly)) {
        if (error) *error = file.errorString();
        return false;
    }
    QJsonParseError parseError;
    const QJsonDocument document = QJsonDocument::fromJson(file.readAll(), &parseError);
    if (parseError.error != QJsonParseError::NoError || !document.isObject()) {
        if (error) *error = parseError.errorString();
        return false;
    }
    return fromJson(document.object(), error);
}
