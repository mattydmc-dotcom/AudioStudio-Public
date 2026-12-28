#pragma once
#include <QObject>
#include <QImage>
#include <QQuickPaintedItem>
#include <QQuickWindow>
#include <QPainter>
#include <QTimer>
#include <QUrl>
#include <QVariant>
#include <mpv/client.h>
#include <mpv/render.h>
#include <algorithm>
#include <cmath>
#include <QDir>
#include <QFileInfo>
#include <QCollator>
#include <QStringList>
#include <QProcess>
#include <QCoreApplication>
#include <QCryptographicHash>
#include <QHash>
#include <QFile>
#include <QDateTime>
#include <QSettings>
#include <QSaveFile>
class QuickPlayback : public QQuickPaintedItem {
 Q_OBJECT
 Q_PROPERTY(QStringList files READ files NOTIFY playlistChanged)
 Q_PROPERTY(int currentIndex READ currentIndex NOTIFY playlistChanged)
 Q_PROPERTY(QString currentName READ currentName NOTIFY playlistChanged)
 Q_PROPERTY(QString error READ error NOTIFY errorChanged)
 Q_PROPERTY(bool playing READ playing NOTIFY progressChanged)
 Q_PROPERTY(double position READ position NOTIFY progressChanged)
 Q_PROPERTY(double duration READ duration NOTIFY progressChanged)
public:
 Q_INVOKABLE void openMultiple(const QVariantList &urls){
  if(urls.size()==1){openDropped(urls.first().toUrl());return;}
  QStringList found;
  for(const auto &v:urls){const QUrl u=v.toUrl();if(!u.isLocalFile())continue;QFileInfo f(u.toLocalFile());if(f.isFile()&&!found.contains(f.absoluteFilePath()))found<<f.absoluteFilePath();}
  if(found.isEmpty()){fail("Nessun file disponibile");return;}
  paths=found;select(0);
 }
 Q_INVOKABLE void openDropped(const QUrl &url){if(!url.isLocalFile())return;QFileInfo f(url.toLocalFile());if(f.isDir())openFolder(url);else if(f.isFile())open(url);}
 Q_INVOKABLE QString thumbnail(int i) const {return i>=0&&i<paths.size()?thumbs.value(paths.at(i)):QString();}
 Q_INVOKABLE QString lengthLabel(int i) const {return i>=0&&i<paths.size()?lengths.value(paths.at(i),QStringLiteral("—")):QString();}
 Q_INVOKABLE void requestPreview(int i){
  if(i<0||i>=paths.size())return;
  QString p=paths.at(i);if(requested.contains(p))return;requested<<p;pending<<p;startPreview();
 }
 explicit QuickPlayback(QQuickItem *parent=nullptr):QQuickPaintedItem(parent) {
  m=mpv_create();
  if(!m){fail("Motore non disponibile");return;}
  mpv_set_option_string(m,"config","no");
  mpv_set_option_string(m,"volume","100");
  mpv_set_option_string(m,"volume-max","150");
  mpv_set_option_string(m,"vo","libmpv");
  mpv_set_option_string(m,"hwdec","auto-copy");
  mpv_set_option_string(m,"sws-scaler","lanczos");
  if(mpv_initialize(m)<0){fail("Inizializzazione fallita");return;}
  const char *api=MPV_RENDER_API_TYPE_SW;
  mpv_render_param params[]={{MPV_RENDER_PARAM_API_TYPE,const_cast<char*>(api)},{MPV_RENDER_PARAM_INVALID,nullptr}};
  if(mpv_render_context_create(&ctx,m,params)<0){fail("Rendering non disponibile");return;}
  connect(&timer,&QTimer::timeout,this,[this]{
   for(int i=0;i<64;i++){auto *e=mpv_wait_event(m,0);if(e->event_id==MPV_EVENT_NONE)break;
    if(e->event_id==MPV_EVENT_END_FILE){auto *end=static_cast<mpv_event_end_file*>(e->data);if(end && end->error<0)fail(QString::fromUtf8(mpv_error_string(end->error)));}
   }
   double p=0,d=0;mpv_get_property(m,"time-pos",MPV_FORMAT_DOUBLE,&p);mpv_get_property(m,"duration",MPV_FORMAT_DOUBLE,&d);
   int paused=0,idle=1;mpv_get_property(m,"pause",MPV_FORMAT_FLAG,&paused);mpv_get_property(m,"idle-active",MPV_FORMAT_FLAG,&idle);bool active=!paused&&!idle;
   if(p!=pos||d!=dur||active!=isPlaying){pos=p;dur=d;isPlaying=active;emit progressChanged();}
   const qreal currentDpr=window()?window()->effectiveDevicePixelRatio():1.0;
   if(currentDpr!=lastDpr){lastDpr=currentDpr;dirty=true;}
   if((mpv_render_context_update(ctx)&MPV_RENDER_UPDATE_FRAME)||dirty){
    const qreal dpr=window()?window()->effectiveDevicePixelRatio():1.0;
    int w=std::max(1,qRound(width()*dpr)),h=std::max(1,qRound(height()*dpr));
    if(textureSize()!=QSize(w,h))setTextureSize(QSize(w,h));
    QImage nextFrame(w,h,QImage::Format_RGB32);nextFrame.fill(Qt::black);
    int size[]={w,h};size_t stride=nextFrame.bytesPerLine();char format[]="bgr0";
    mpv_render_param render[]={{MPV_RENDER_PARAM_SW_SIZE,size},{MPV_RENDER_PARAM_SW_FORMAT,format},{MPV_RENDER_PARAM_SW_STRIDE,&stride},{MPV_RENDER_PARAM_SW_POINTER,nextFrame.bits()},{MPV_RENDER_PARAM_INVALID,nullptr}};
    if(mpv_render_context_render(ctx,render)>=0){dirty=false; bool nonblack=false; for(int y=0;y<h;y++){auto *row=reinterpret_cast<QRgb*>(nextFrame.scanLine(y));for(int x=0;x<w;x++){row[x]|=0xff000000u;if((row[x]&0x00ffffff)!=0)nonblack=true;}} frame=nextFrame; rendered=nonblack; update();}
   }
  });timer.start(16);
  connect(this,&QQuickItem::widthChanged,this,[this]{dirty=true;});
  connect(this,&QQuickItem::heightChanged,this,[this]{dirty=true;});
 }
 ~QuickPlayback() override {timer.stop();if(ctx)mpv_render_context_free(ctx);if(m)mpv_terminate_destroy(m);}
 void paint(QPainter *p) override {p->fillRect(boundingRect(),Qt::black);if(!frame.isNull()){p->setRenderHint(QPainter::SmoothPixmapTransform,true);p->drawImage(boundingRect(),frame);}}
 bool hasVideoFrame()const{return rendered;}
 bool playing()const{return isPlaying;}
 Q_INVOKABLE void togglePlayback(){if(!ctx||index<0)return;int idle=1;mpv_get_property(m,"idle-active",MPV_FORMAT_FLAG,&idle);if(idle){pause(false);select(index);}else pause(isPlaying);}
 QString error()const{return err;} double position()const{return pos;} double duration()const{return dur;}
 QStringList files()const{QStringList names;for(const auto &p:paths)names<<QFileInfo(p).fileName();return names;}
 int currentIndex()const{return index;}
 QString currentName()const{return index>=0?QFileInfo(paths.at(index)).fileName():QString();}
 Q_INVOKABLE void open(const QUrl &url){if(!url.isLocalFile())return;QFileInfo f(url.toLocalFile());scan(f.absolutePath(),f.absoluteFilePath());}
 Q_INVOKABLE void openFolder(const QUrl &url){if(url.isLocalFile())scan(url.toLocalFile(),QString());}
 Q_INVOKABLE void select(int i){if(!ctx||i<0||i>=paths.size())return;index=i;rendered=false;frame=QImage();update();err.clear();emit errorChanged();emit playlistChanged();auto path=paths.at(i).toUtf8();const char *a[]={"loadfile",path.constData(),"replace",nullptr};int rc=mpv_command_async(m,0,a);if(rc<0)fail(QString::fromUtf8(mpv_error_string(rc)));else pause(false);}
 Q_INVOKABLE void previous(){select(index-1);}
 Q_INVOKABLE void next(){select(index+1);}

 Q_INVOKABLE void pause(bool paused){if(!ctx)return;int v=paused;mpv_set_property_async(m,0,"pause",MPV_FORMAT_FLAG,&v);}
 Q_INVOKABLE void volume(double v){v=std::clamp(v,0.0,150.0);if(ctx)mpv_set_property_async(m,0,"volume",MPV_FORMAT_DOUBLE,&v);}
 Q_INVOKABLE void seek(double seconds){
  if(!ctx||dur<=0||!std::isfinite(seconds))return;
  const QByteArray target=QByteArray::number(std::clamp(seconds,0.0,dur),'f',3);
  const char *a[]={"seek",target.constData(),"absolute+exact",nullptr};mpv_command_async(m,0,a);
 }
 double actualVolume() const {double v=0;if(m)mpv_get_property(m,"volume",MPV_FORMAT_DOUBLE,&v);return v;}
 Q_INVOKABLE void stop(){if(ctx){const char *a[]={"stop",nullptr};mpv_command_async(m,0,a);}}
signals:
 void playlistChanged();
 void previewChanged();
 void errorChanged();void progressChanged();
private:
 QStringList paths;int index=-1;
 QStringList requested,pending; QHash<QString,QString> thumbs,lengths; bool previewBusy=false;
 QString executable(const QString &name){QString local=QCoreApplication::applicationDirPath()+"/"+name+".exe";return QFile::exists(local)?local:name;}
 void startPreview(){
  if(previewBusy||pending.isEmpty())return;
  previewBusy=true;QString p=pending.takeFirst();auto *probe=new QProcess(this);
  connect(probe,&QProcess::finished,this,[this,probe,p](int code,QProcess::ExitStatus){
   bool ok=false;double seconds=QString::fromUtf8(probe->readAllStandardOutput()).trimmed().toDouble(&ok);
   if(code==0&&ok&&seconds>=0){qint64 n=qint64(seconds);lengths[p]=QString("%1:%2:%3").arg(n/3600,2,10,QChar('0')).arg(n/60%60,2,10,QChar('0')).arg(n%60,2,10,QChar('0'));}
   probe->deleteLater();emit previewChanged();makeThumb(p,ok?seconds:0);
  });
  connect(probe,&QProcess::errorOccurred,this,[this,probe,p](QProcess::ProcessError e){if(e==QProcess::FailedToStart){probe->deleteLater();makeThumb(p,0);}});
  probe->start(executable("ffprobe"),{"-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",p});
  QTimer::singleShot(15000,probe,[probe]{if(probe->state()!=QProcess::NotRunning)probe->kill();});
 }
 void makeThumb(const QString &p,double seconds){
  QString dir=QCoreApplication::applicationDirPath()+"/cache/thumbnails";QDir().mkpath(dir);
  QFileInfo fi(p);QString key=QString::fromLatin1(QCryptographicHash::hash((p+QString::number(fi.size())+QString::number(fi.lastModified().toMSecsSinceEpoch())).toUtf8(),QCryptographicHash::Sha256).toHex());
  QString out=dir+"/"+key+".jpg";
  if(QFileInfo(out).size()>0){thumbs[p]=QUrl::fromLocalFile(out).toString();previewBusy=false;emit previewChanged();startPreview();return;}
  auto *proc=new QProcess(this);
  connect(proc,&QProcess::finished,this,[this,proc,p,out](int code,QProcess::ExitStatus){if(code==0&&QFileInfo(out).size()>0)thumbs[p]=QUrl::fromLocalFile(out).toString();else QFile::remove(out);proc->deleteLater();previewBusy=false;emit previewChanged();startPreview();});
  connect(proc,&QProcess::errorOccurred,this,[this,proc](QProcess::ProcessError e){if(e==QProcess::FailedToStart){proc->deleteLater();previewBusy=false;startPreview();}});
  proc->start(executable("ffmpeg"),{"-nostdin","-v","error","-y","-ss",QString::number(std::min(5.0,std::max(0.0,seconds*0.1))),"-i",p,"-frames:v","1","-vf","scale=176:100:force_original_aspect_ratio=decrease","-threads","1",out});
  QTimer::singleShot(15000,proc,[proc]{if(proc->state()!=QProcess::NotRunning)proc->kill();});
 }

 void scan(const QString &dir,const QString &selected){QStringList found;const QStringList ext={"mp4","mkv","avi","mov","wmv","webm","m4v","flv","mpeg","mpg","ts","m2ts","3gp"};for(const auto &f:QDir(dir).entryInfoList(QDir::Files|QDir::Readable))if(ext.contains(f.suffix().toLower())||f.absoluteFilePath()==selected)found<<f.absoluteFilePath();QCollator c;c.setNumericMode(true);std::sort(found.begin(),found.end(),[&](const QString&a,const QString&b){return c.compare(QFileInfo(a).fileName(),QFileInfo(b).fileName())<0;});if(found.isEmpty()){fail("Nessun video nella cartella");return;}paths=found;int i=paths.indexOf(selected);select(i<0?0:i);}

 void fail(const QString &s){err=s;emit errorChanged();}
 mpv_handle *m=nullptr;mpv_render_context *ctx=nullptr;QTimer timer;QImage frame;QString err;double pos=0,dur=0;bool isPlaying=false;qreal lastDpr=0;bool dirty=true;bool rendered=false;
};

