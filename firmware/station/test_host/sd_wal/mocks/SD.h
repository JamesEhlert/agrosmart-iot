// Sistema de arquivos FAT em memória, com injeção de falhas, para testar a fila e o histórico.
#pragma once
#include <cstdint>
#include <cstddef>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <map>
#include <memory>
#include <set>
#include <string>
#include <vector>
#define FILE_READ "r"
#define FILE_WRITE "w"
#define FILE_APPEND "a"
#define CARD_NONE 0
#define CARD_SD 2
class SPIClass;

struct MockNode { bool dir = false; std::string data; };

struct MockFs {
  std::map<std::string, MockNode> nodes;  // caminho absoluto -> nó
  std::set<std::string> failOpen, failRemove, failRename;
  int failSeekCount = 0;
  int failBeginCount = 0;  // v5.28.1: próximas N montagens falham (cartão "não pronto")
  int dropWrites = 0;      // v5.28.1: próximas N escritas "dão certo" mas não gravam nada
  int readBudget = -1;     // v5.33.0 (FW-SD-SKIP-01): bytes que ainda saem antes de o cartão "morrer" na leitura (-1 = sem limite)
  int garbleBytes = 0;     // v5.33.0 (FW-SD-SKIP-01): próximos N bytes lidos saem trocados (leitura instável)
  uint64_t totalBytes = 0; // v5.30.0: tamanho do cartão (0 = medida falha, como antes)
  uint64_t extraUsed = 0;  // v5.30.0: espaço ocupado fora dos arquivos simulados
  // v5.32.2 (FW-SD-RAM-01): como o FATFS real, só `maxFiles` arquivos comuns abertos ao mesmo tempo
  // (pasta não ocupa vaga). Abrir além do limite falha, e o pico fica registrado para o teste.
  int maxFiles = 5;
  int openFiles = 0;
  int peakOpenFiles = 0;
  int openRefused = 0;
  bool exists(const std::string& p) const { return p == "/" || nodes.count(p) > 0; }
  static std::string parent(const std::string& p) {
    size_t i = p.find_last_of('/');
    return i == 0 ? "/" : p.substr(0, i);
  }
};
extern MockFs g_fs;

class File {
 public:
  File() {}
  File(const std::string& path, const std::string& mode) : path_(path), mode_(mode), ok_(true) {
    if (path == "/" || (g_fs.nodes.count(path) && g_fs.nodes[path].dir)) {
      dir_ = true;
      for (auto& kv : g_fs.nodes) {
        if (kv.first != path && MockFs::parent(kv.first) == path) children_.push_back(kv.first);
      }
    } else {
      if (g_fs.openFiles >= g_fs.maxFiles) { g_fs.openRefused++; ok_ = false; return; }
      g_fs.openFiles++;
      if (g_fs.openFiles > g_fs.peakOpenFiles) g_fs.peakOpenFiles = g_fs.openFiles;
      slot_ = std::shared_ptr<int>(new int(0), [](int* v) { g_fs.openFiles--; delete v; });
    }
  }
  explicit operator bool() const { return ok_; }
  size_t size() const { return g_fs.nodes.count(path_) ? g_fs.nodes[path_].data.size() : 0; }
  bool seek(uint32_t pos) {
    if (g_fs.failSeekCount > 0) { g_fs.failSeekCount--; return false; }
    if (pos > size()) return false;
    pos_ = pos; return true;
  }
  int available() { return static_cast<int>(size() - pos_); }
  int read() {
    if (pos_ >= size()) return -1;
    if (g_fs.readBudget == 0) return -1;
    if (g_fs.readBudget > 0) g_fs.readBudget--;
    unsigned char c = static_cast<unsigned char>(g_fs.nodes[path_].data[pos_++]);
    if (g_fs.garbleBytes > 0 && c != '\n') { g_fs.garbleBytes--; return '#'; }
    return c;
  }
  size_t position() const { return pos_; }
  size_t write(const uint8_t* b, size_t n) {
    if (mode_ == "r") return 0;
    if (g_fs.dropWrites > 0) { g_fs.dropWrites--; return n; }
    g_fs.nodes[path_].data.append(reinterpret_cast<const char*>(b), n); return n;
  }
  size_t write(uint8_t c) { return write(&c, 1); }
  size_t println(const char* t) { size_t n = write(reinterpret_cast<const uint8_t*>(t), strlen(t)); return n + write('\n'); }
  size_t printf(const char* fmt, ...) __attribute__((format(printf, 2, 3))) {
    char b[512]; va_list ap; va_start(ap, fmt); int n = vsnprintf(b, sizeof(b), fmt, ap); va_end(ap);
    return n > 0 ? write(reinterpret_cast<const uint8_t*>(b), static_cast<size_t>(n)) : 0;
  }
  void flush() {}
  void close() { ok_ = false; slot_.reset(); }
  const char* name() const { size_t i = path_.find_last_of('/'); name_ = path_.substr(i + 1); return name_.c_str(); }
  bool isDirectory() const { return dir_; }
  File openNextFile() {
    if (!dir_ || next_ >= children_.size()) return File();
    return File(children_[next_++], "r");
  }
 private:
  std::string path_, mode_;
  mutable std::string name_;
  bool ok_ = false, dir_ = false;
  size_t pos_ = 0;
  std::vector<std::string> children_;
  size_t next_ = 0;
  std::shared_ptr<int> slot_;  // vaga de arquivo aberto (liberada no close ou quando a última cópia some)
};

class SDFS {
 public:
  bool begin(int, SPIClass&, uint32_t, const char* = "/sd", uint8_t maxFiles = 5, bool = false) {
    if (g_fs.failBeginCount > 0) { g_fs.failBeginCount--; return false; }
    g_fs.maxFiles = maxFiles;
    return true;
  }
  void end() {}
  int cardType() { return CARD_SD; }
  bool exists(const char* p) { return g_fs.exists(p); }
  File open(const char* p, const char* mode = FILE_READ) {
    std::string s(p), m(mode);
    if (g_fs.failOpen.count(s)) return File();
    if (m == "r") { if (!g_fs.exists(s)) return File(); return File(s, m); }
    if (!g_fs.exists(MockFs::parent(s))) return File();
    if (g_fs.nodes.count(s) && g_fs.nodes[s].dir) return File();
    if (m == "w") g_fs.nodes[s].data.clear(); else g_fs.nodes[s];
    return File(s, m);
  }
  bool remove(const char* p) {
    std::string s(p);
    if (g_fs.failRemove.count(s)) return false;
    return g_fs.nodes.erase(s) > 0;
  }
  bool mkdir(const char* p) {
    std::string s(p);
    if (g_fs.exists(s) || !g_fs.exists(MockFs::parent(s))) return false;
    g_fs.nodes[s].dir = true; return true;
  }
  uint64_t totalBytes() { return g_fs.totalBytes; }
  uint64_t usedBytes() {
    uint64_t u = g_fs.extraUsed;
    for (auto& kv : g_fs.nodes) u += kv.second.data.size();
    return u;
  }
  bool rmdir(const char* p) {
    std::string s(p);
    if (!g_fs.nodes.count(s) || !g_fs.nodes[s].dir) return false;
    for (auto& kv : g_fs.nodes) if (MockFs::parent(kv.first) == s && kv.first != s) return false;
    g_fs.nodes.erase(s); return true;
  }
  bool rename(const char* a, const char* b) {
    std::string s(a), d(b);
    if (g_fs.failRename.count(s) || !g_fs.nodes.count(s) || g_fs.exists(d) || !g_fs.exists(MockFs::parent(d))) return false;
    g_fs.nodes[d] = g_fs.nodes[s]; g_fs.nodes.erase(s); return true;
  }
};
extern SDFS SD;
