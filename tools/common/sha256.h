#pragma once
#include <windows.h>
#include <bcrypt.h>
#include <array>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <stdexcept>

namespace checksum {
class Sha256 {
    BCRYPT_ALG_HANDLE algorithm_{};
    BCRYPT_HASH_HANDLE hash_{};

  public:
    Sha256() {
        if (BCryptOpenAlgorithmProvider(&algorithm_, BCRYPT_SHA256_ALGORITHM, nullptr, 0))
            throw std::runtime_error("Cannot open SHA-256 provider");
        if (BCryptCreateHash(algorithm_, &hash_, nullptr, 0, nullptr, 0, 0)) {
            BCryptCloseAlgorithmProvider(algorithm_, 0);
            throw std::runtime_error("Cannot initialize SHA-256");
        }
    }
    Sha256(const Sha256 &) = delete;
    Sha256 &operator=(const Sha256 &) = delete;
    ~Sha256() {
        BCryptDestroyHash(hash_);
        BCryptCloseAlgorithmProvider(algorithm_, 0);
    }
    void update(const void *data, ULONG bytes) {
        if (BCryptHashData(hash_, static_cast<PUCHAR>(const_cast<void *>(data)), bytes, 0))
            throw std::runtime_error("SHA-256 update failed");
    }
    std::string finish() {
        std::array<unsigned char, 32> digest{};
        if (BCryptFinishHash(hash_, digest.data(), digest.size(), 0))
            throw std::runtime_error("SHA-256 finalization failed");
        std::ostringstream out;
        for (unsigned byte : digest)
            out << std::hex << std::setfill('0') << std::setw(2) << byte;
        return out.str();
    }
};
inline std::string file(const std::filesystem::path &path) {
    std::ifstream input(path, std::ios::binary);
    if (!input)
        throw std::runtime_error("Cannot open " + path.u8string());
    Sha256 hash;
    std::array<char, 65536> block;
    while (input) {
        input.read(block.data(), block.size());
        hash.update(block.data(), static_cast<ULONG>(input.gcount()));
    }
    if (!input.eof())
        throw std::runtime_error("Cannot read " + path.u8string());
    return hash.finish();
}
} // namespace checksum
