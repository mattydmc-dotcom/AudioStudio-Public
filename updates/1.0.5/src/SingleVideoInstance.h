#pragma once
#ifdef Q_OS_WIN
#include <windows.h>
#include <QCoreApplication>
#include <QCryptographicHash>
#include <QDir>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QStringList>
#include <QTimer>
#include <functional>
#include <string>

// Standalone Video Studio only. Session-local, per executable, with acknowledged
// path-only messages. Embedded suite and diagnostic modes do not participate.
class SingleVideoInstance {
    HANDLE lock = nullptr;
    HWND receiver = nullptr;
    std::wstring bridge;
public:
    std::function<void(QStringList)> open;
    ~SingleVideoInstance() {
        if(receiver) DestroyWindow(receiver);
        if(lock) CloseHandle(lock);
    }
    enum Result { Primary, Forwarded, Failed };
    Result start(const QStringList &paths) {
        auto key = QCryptographicHash::hash(QDir::cleanPath(QCoreApplication::applicationFilePath()).toCaseFolded().toUtf8(),
                                            QCryptographicHash::Sha256).toHex().left(32);
        bridge = (QStringLiteral("AudioStudio.Video.")+QString::fromLatin1(key)).toStdWString();
        const auto mutexName = std::wstring(L"Local\\")+bridge;
        lock=CreateMutexW(nullptr,FALSE,mutexName.c_str());
        if(!lock)return Failed;
        if(GetLastError()==ERROR_ALREADY_EXISTS) {
            HWND other=nullptr;
            for(int i=0;i<100&&!other;++i) {
                other=FindWindowExW(HWND_MESSAGE,nullptr,bridge.c_str(),nullptr);
                if(!other)Sleep(50);
            }
            if(!other)return Failed;
            DWORD pid=0;GetWindowThreadProcessId(other,&pid);AllowSetForegroundWindow(pid);
            QJsonArray a;for(const auto &path:paths)a.append(path);
            const QByteArray payload=QJsonDocument(a).toJson(QJsonDocument::Compact);
            if(payload.size()>65536)return Failed;
            COPYDATASTRUCT copy{0x41535631,DWORD(payload.size()),const_cast<char*>(payload.constData())};
            DWORD_PTR ack=0;
            return SendMessageTimeoutW(other,WM_COPYDATA,0,reinterpret_cast<LPARAM>(&copy),
                SMTO_ABORTIFHUNG|SMTO_BLOCK,5000,&ack)&&ack==1 ? Forwarded : Failed;
        }
        WNDCLASSW wc{};wc.lpfnWndProc=proc;wc.hInstance=GetModuleHandleW(nullptr);wc.lpszClassName=bridge.c_str();
        if(!RegisterClassW(&wc))return Failed;
        receiver=CreateWindowExW(0,bridge.c_str(),L"",0,0,0,0,0,HWND_MESSAGE,nullptr,wc.hInstance,this);
        return receiver?Primary:Failed;
    }
private:
    static LRESULT CALLBACK proc(HWND hwnd,UINT message,WPARAM w,LPARAM l) {
        if(message==WM_NCCREATE){
            const auto *cs=reinterpret_cast<CREATESTRUCTW*>(l);
            SetWindowLongPtrW(hwnd,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(cs->lpCreateParams));
        }
        auto *self=reinterpret_cast<SingleVideoInstance*>(GetWindowLongPtrW(hwnd,GWLP_USERDATA));
        if(message==WM_COPYDATA&&self&&self->open){
            const auto *copy=reinterpret_cast<COPYDATASTRUCT*>(l);
            if(!copy||copy->dwData!=0x41535631||!copy->lpData||copy->cbData>65536)return 0;
            const auto json=QJsonDocument::fromJson(QByteArray(static_cast<const char*>(copy->lpData),int(copy->cbData)));
            if(!json.isArray()||json.array().size()>1000)return 0;
            QStringList paths;
            for(const auto &item:json.array()){
                if(!item.isString()||!QFileInfo(item.toString()).isFile())return 0;
                paths<<QFileInfo(item.toString()).absoluteFilePath();
            }
            QTimer::singleShot(0,QCoreApplication::instance(),[self,paths]{if(self->open)self->open(paths);});
            return 1;
        }
        return DefWindowProcW(hwnd,message,w,l);
    }
};
#endif
