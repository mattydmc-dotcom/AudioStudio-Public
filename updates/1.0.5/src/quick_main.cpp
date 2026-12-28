#include <QGuiApplication>
#include <QIcon>
#include <QQmlApplicationEngine>
#include <qqml.h>
#include <QTimer>
#include <QDebug>
#include <QQuickWindow>
#include <QWindow>
#include <QSaveFile>
#include <QFileInfo>
#include <QJsonObject>
#include <QJsonDocument>
#include <memory>
#ifdef Q_OS_WIN
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif
#include "QuickPlayback.h"
#include "SingleVideoInstance.h"
int main(int argc,char **argv){
 QGuiApplication app(argc,argv);
 app.setApplicationName("Video Studio");app.setApplicationVersion("1.0.5");
#ifdef Q_OS_WIN
 QIcon brand(":/VideoStudio.ico.png");
 if(brand.pixmap(32,32).isNull())return 70;
 app.setWindowIcon(brand);
#else
 app.setWindowIcon(QIcon(":/assets/logo.svg"));
#endif
 auto args=app.arguments();
#ifdef Q_OS_WIN
 SingleVideoInstance instance;
 bool standalone=true;
 for(int i=1;i<args.size();++i)if(args.at(i).startsWith("--"))standalone=false;
 const int instanceTest=args.indexOf("--test-instance");
 if(instanceTest>=0)standalone=true;
 if(standalone){
  QStringList paths;for(int i=1;i<args.size();++i)if(QFileInfo(args.at(i)).isFile())paths<<QFileInfo(args.at(i)).absoluteFilePath();
  const auto result=instance.start(paths);
  if(result==SingleVideoInstance::Forwarded)return 0;
  if(result==SingleVideoInstance::Failed){MessageBoxW(nullptr,L"Video Studio è già in avvio o non risponde. Riprova tra poco.",L"AudioStudio",MB_OK|MB_ICONWARNING);return 77;}
 }
#endif
 qmlRegisterType<QuickPlayback>("VideoStudio",1,0,"PlaybackSurface");
 // The foreign parent must remain alive until the QML window is destroyed.
 std::unique_ptr<QWindow> suiteParent;
 QQmlApplicationEngine engine;
 engine.load(QUrl("qrc:/prototype/FunctionalPlayer.qml"));
 if(engine.rootObjects().isEmpty())return 1;
#ifdef Q_OS_WIN
 if(standalone){
  auto *window=qobject_cast<QQuickWindow*>(engine.rootObjects().first());
  auto *surface=engine.rootObjects().first()->findChild<QuickPlayback*>();
  if(!window||!surface)return 78;
  instance.open=[window,surface](const QStringList &paths){
   if(!paths.isEmpty()){
    QVariantList urls;for(const auto &path:paths)urls<<QUrl::fromLocalFile(path);
    surface->openMultiple(urls);
   }
   HWND hwnd=reinterpret_cast<HWND>(window->winId());
   if(IsIconic(hwnd))ShowWindow(hwnd,SW_RESTORE);
   window->raise();window->requestActivate();SetForegroundWindow(hwnd);
  };
 }
#endif
#ifdef Q_OS_WIN
 if(instanceTest>=0){
  if(instanceTest+2>=args.size())return 85;
  auto *surface=engine.rootObjects().first()->findChild<QuickPlayback*>();
  const QString first=args.at(instanceTest+1),second=args.at(instanceTest+2);
  surface->open(QUrl::fromLocalFile(first));
  auto *client=new QProcess(&app);
  QTimer::singleShot(2200,&app,[&app,client,second]{client->start(QCoreApplication::applicationFilePath(),{second});});
  QTimer::singleShot(8500,&app,[&app,surface,client,second]{
   const bool passed=client->state()==QProcess::NotRunning&&client->exitStatus()==QProcess::NormalExit&&client->exitCode()==0&&
      surface->currentName()==QFileInfo(second).fileName()&&surface->position()>1&&surface->hasVideoFrame()&&surface->error().isEmpty();
   app.exit(passed?0:86);
  });
  return app.exec();
 }
#endif
 // In suite mode the launcher supplies a native child host and a unique local
 // session directory. Standalone and all other CLI modes remain unchanged.
 int suiteArg=args.indexOf("--suite-parent");
 if(suiteArg>=0){
#ifdef Q_OS_WIN
  int stateArg=args.indexOf("--suite-state");
  if(suiteArg+1>=args.size() || stateArg<0 || stateArg+1>=args.size())return 71;
  bool ok=false;
  quintptr hostId=args.at(suiteArg+1).toULongLong(&ok);
  HWND host=reinterpret_cast<HWND>(hostId);
  if(!ok||!host||!IsWindow(host))return 72;
  auto *win=qobject_cast<QQuickWindow*>(engine.rootObjects().first());
  if(!win)return 73;
  suiteParent.reset(QWindow::fromWinId(static_cast<WId>(hostId)));
  if(!suiteParent)return 74;
  win->setFlags(Qt::FramelessWindowHint);
  win->setParent(suiteParent.get());
  win->show();
  HWND child=reinterpret_cast<HWND>(win->winId());
  if(!child || GetParent(child)!=host)return 75;
  const QString statePath=args.at(stateArg+1);
  const QString stopPath=statePath+QStringLiteral(".quit");
  QByteArray lastState;
  auto update=[&]{
   if(!IsWindow(host) || QFileInfo::exists(stopPath)){app.quit();return;}
   RECT rect{};
   if(GetClientRect(host,&rect)){
    RECT current{};
    if(GetClientRect(child,&current) && (current.right!=rect.right || current.bottom!=rect.bottom))
     SetWindowPos(child,nullptr,0,0,qMax(1,int(rect.right)),qMax(1,int(rect.bottom)),SWP_NOZORDER|SWP_NOACTIVATE);
   }
   QJsonObject state{{"pid",qint64(app.applicationPid())},{"hwnd",QString::number(quintptr(child))},
                     {"light",win->property("light").toBool()},{"fullscreen",win->property("fullMode").toBool()}};
   QByteArray bytes=QJsonDocument(state).toJson(QJsonDocument::Compact);
   if(bytes!=lastState){
    QSaveFile report(statePath);
    if(report.open(QIODevice::WriteOnly) && report.write(bytes)==bytes.size() && report.commit())lastState=bytes;
   }
  };
  // Explicit initial position; subsequent changes follow the native host.
  RECT rect{};
  if(GetClientRect(host,&rect))SetWindowPos(child,nullptr,0,0,qMax(1,int(rect.right)),qMax(1,int(rect.bottom)),SWP_NOZORDER|SWP_NOACTIVATE);
  QTimer sync;
  QObject::connect(&sync,&QTimer::timeout,&app,update);
  sync.start(100);
  update();
  return app.exec();
#else
  return 76;
#endif
 }
 int precision=args.indexOf("--test-precision");
 if(precision>=0){
  if(precision+1>=args.size())return 80;
  auto *surface=engine.rootObjects().first()->findChild<QuickPlayback*>();
  if(!surface)return 81;
  surface->open(QUrl::fromLocalFile(args.at(precision+1)));
  QTimer::singleShot(2500,&app,[&app,surface]{
   if(surface->duration()<8||std::abs(surface->actualVolume()-100)>1){app.exit(82);return;}
   surface->pause(true);surface->seek(5.25);surface->volume(125);
   QTimer::singleShot(1500,&app,[&app,surface]{
    if(std::abs(surface->position()-5.25)>0.35||std::abs(surface->actualVolume()-125)>1){app.exit(83);return;}
    surface->seek(5.75);
    QTimer::singleShot(1200,&app,[&app,surface]{app.exit(std::abs(surface->position()-5.75)<0.35?0:84);});
   });
  });
 }
 int test=args.indexOf("--test-playback");
 if(test>=0){
  if(test+1>=args.size())return 2;
  auto *surface=engine.rootObjects().first()->findChild<QuickPlayback*>();
  if(!surface)return 3;
  surface->open(QUrl::fromLocalFile(args.at(test+1)));
  QTimer::singleShot(5000,&app,[&app,surface]{
   qInfo()<<"Playback position"<<surface->position()<<"duration"<<surface->duration()<<"error"<<surface->error();
   app.exit(surface->error().isEmpty() && surface->position()>1 && surface->duration()>5 && surface->hasVideoFrame()?0:4);
  });
 }
 int nav=args.indexOf("--test-navigation");
 if(nav>=0){
  if(nav+1>=args.size())return 10;
  auto *surface=engine.rootObjects().first()->findChild<QuickPlayback*>();
  if(!surface)return 11;
  surface->open(QUrl::fromLocalFile(args.at(nav+1)));
  const QStringList expected={"Video 1.mp4","Video 2.mp4","Video 10.mp4"};
  if(surface->files()!=expected || surface->currentIndex()!=1)return 12;
  surface->previous();if(surface->currentIndex()!=0)return 13;
  surface->previous();if(surface->currentIndex()!=0)return 14;
  surface->next();if(surface->currentIndex()!=1)return 15;
  surface->next();if(surface->currentIndex()!=2)return 16;
  surface->next();if(surface->currentIndex()!=2)return 17;
  surface->select(0);if(surface->currentName()!=expected.first())return 18;
  QTimer::singleShot(5000,&app,[&app,surface]{
   qInfo()<<"Navigation final file"<<surface->currentName()<<"position"<<surface->position();
   app.exit(surface->currentIndex()==0 && surface->position()>1 && surface->hasVideoFrame() && surface->error().isEmpty()?0:19);
  });
 }
 int preview=args.indexOf("--test-preview");
 if(preview>=0){
  if(preview+1>=args.size())return 20;
  auto *surface=engine.rootObjects().first()->findChild<QuickPlayback*>();
  if(!surface)return 21;
  surface->open(QUrl::fromLocalFile(args.at(preview+1)));
  int i=surface->currentIndex();if(i<0)return 22;
  surface->requestPreview(i);
  QTimer::singleShot(20000,&app,[&app,surface,i]{
   QImage image(QUrl(surface->thumbnail(i)).toLocalFile());
   qInfo()<<"Preview"<<image.size()<<"duration"<<surface->lengthLabel(i);
   app.exit(!image.isNull() && surface->lengthLabel(i)=="00:00:12"?0:23);
  });
 }
 int capture=args.indexOf("--capture-ui");
 if(capture>=0){
  if(capture+2>=args.size())return 30;
  auto *window=qobject_cast<QQuickWindow*>(engine.rootObjects().first());
  auto *surface=engine.rootObjects().first()->findChild<QuickPlayback*>();
  if(!window || !surface)return 31;
  surface->open(QUrl::fromLocalFile(args.at(capture+1)));
  if(surface->files().size()!=3)return 32;
  for(int i=0;i<3;++i)surface->requestPreview(i);
  auto *timer=new QTimer(&app);
  QObject::connect(timer,&QTimer::timeout,&app,[&,window,surface,timer,capture]{
   if(!surface->error().isEmpty()){app.exit(33);return;}
   if(surface->position()<1 || !surface->hasVideoFrame())return;
   for(int i=0;i<3;++i){
    if(QImage(QUrl(surface->thumbnail(i)).toLocalFile()).isNull() || surface->lengthLabel(i)!=QString("00:00:%1").arg(40+i*5))return;
   }
   timer->stop();
   QTimer::singleShot(1000,&app,[&,window,surface,capture]{
    if(!surface->hasVideoFrame() || !surface->error().isEmpty()){app.exit(34);return;}
    const QImage screenshot=window->grabWindow();
    if(screenshot.isNull()){app.exit(35);return;}
    const QRectF region=surface->mapRectToScene(surface->boundingRect());
    const double scale=screenshot.devicePixelRatio();
    const QRect sample=QRectF(region.x()*scale,region.y()*scale,region.width()*scale,region.height()*scale).toAlignedRect().intersected(screenshot.rect());
    int colorful=0,total=0;
    for(int y=sample.top();y<=sample.bottom();y+=4)for(int x=sample.left();x<=sample.right();x+=4){
     const QColor p=screenshot.pixelColor(x,y);
     if(std::max({p.red(),p.green(),p.blue()})-std::min({p.red(),p.green(),p.blue()})>70)++colorful;
     ++total;
    }
    const bool saved=screenshot.save(args.at(capture+2));
    qInfo()<<"Captured video region colorful samples"<<colorful<<"of"<<total;
    app.exit(saved && total>0 && colorful>total/10?0:37);
   });
  });
  timer->start(500);
  QTimer::singleShot(35000,&app,[&app]{app.exit(36);});
 }
 int endurance=args.indexOf("--test-endurance");
 if(endurance>=0){
  if(endurance+1>=args.size())return 50;
  auto *surface=engine.rootObjects().first()->findChild<QuickPlayback*>();
  if(!surface)return 51;
  surface->open(QUrl::fromLocalFile(args.at(endurance+1)));
  auto *timer=new QTimer(&app);
  auto *cycles=new int(0);
  QObject::connect(timer,&QTimer::timeout,&app,[&app,surface,timer,cycles]{
   if(!surface->error().isEmpty()||!surface->hasVideoFrame()||surface->position()<1){app.exit(52);return;}
   if(++*cycles>=30){timer->stop();app.exit(0);return;}
   if(surface->currentIndex()==0)surface->next();else surface->previous();
  });
  timer->start(10000);
 }
 int multi=args.indexOf("--test-multiple");
 if(multi>=0){
  if(multi+2>=args.size())return 40;
  auto *surface=engine.rootObjects().first()->findChild<QuickPlayback*>();
  if(!surface)return 41;
  surface->openMultiple({QUrl::fromLocalFile(args.at(multi+1)),QUrl::fromLocalFile(args.at(multi+2))});
  if(surface->files().size()!=2||surface->currentIndex()!=0)return 42;
  surface->next();if(surface->currentIndex()!=1)return 43;
  QTimer::singleShot(5000,&app,[&app,surface]{app.exit(surface->position()>1&&surface->hasVideoFrame()&&surface->error().isEmpty()?0:44);});
 } else if(args.size()>1 && !args.at(1).startsWith("--")){
  auto *surface=engine.rootObjects().first()->findChild<QuickPlayback*>();
  if(surface){QVariantList urls;for(int i=1;i<args.size();++i)if(args.at(i)!="--verify-shell-open")urls<<QUrl::fromLocalFile(QFileInfo(args.at(i)).absoluteFilePath());surface->openMultiple(urls);if(args.contains("--verify-shell-open"))QTimer::singleShot(5000,&app,[&app,surface,args]{app.exit(surface->currentName()==QFileInfo(args.at(1)).fileName()&&surface->position()>1&&surface->hasVideoFrame()&&surface->error().isEmpty()?0:60);});}
 }
 return app.exec();
}

