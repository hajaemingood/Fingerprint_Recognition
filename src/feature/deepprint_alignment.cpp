#include "deepprint_alignment.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <stdexcept>

namespace fingerprint {
std::vector<float> alignInput(const std::vector<float> &image, const std::string &mode, AlignmentInfo *info) {
    constexpr int side = 299, block = 16, cells = side / block;
    std::array<std::array<bool, cells>, cells> active{};
    std::array<int, cells> rows{}, cols{};
    for (int y = 0; y < cells; ++y)
        for (int x = 0; x < cells; ++x) {
            double sum = 0, squares = 0;
            int dark = 0;
            for (int j = 0; j < block; ++j)
                for (int i = 0; i < block; ++i) {
                    auto v = std::nearbyint(255 * image[(y * block + j) * side + x * block + i]);
                    sum += v;
                    squares += v * v;
                    dark += v < 180;
                }
            constexpr int n = block * block;
            active[y][x] = squares / n - (sum / n) * (sum / n) >= 144 && dark >= .08 * n;
            if (active[y][x]) {
                ++rows[y];
                ++cols[x];
            }
        }
    double cx = 0, cy = 0, xx = 0, xy = 0, yy = 0;
    int n = 0;
    for (int y = 0; y < cells; ++y)
        for (int x = 0; x < cells; ++x)
            if (active[y][x] && rows[y] >= 2 && cols[x] >= 2) {
                double a = x * block + 8, b = y * block + 8;
                cx += a;
                cy += b;
                xx += a * a;
                xy += a * b;
                yy += b * b;
                ++n;
            }
    if (info)
        *info = {n, 0, 0};
    if (n < 16)
        return image;
    cx /= n;
    cy /= n;
    xx = xx / n - cx * cx;
    xy = xy / n - cx * cy;
    yy = yy / n - cy * cy;
    double strength = mode == "half-center" ? .5 : 1;
    auto tx = std::nearbyint(std::clamp((149.5 - cx) * strength, -18., 18.));
    auto ty = std::nearbyint(std::clamp((149.5 - cy) * strength, -18., 18.));
    if (info)
        *info = {n, int(tx), int(ty)};
    double radians = 0;
    if (mode == "center-roll") {
        double delta = std::hypot(xx - yy, 2 * xy), angle = .5 * std::atan2(2 * xy, yy - xx);
        if (xx + yy + delta >= 1.25 * (xx + yy - delta) && std::abs(angle) <= std::acos(-1.) / 6)
            radians = std::clamp(angle, -std::acos(-1.) / 15, std::acos(-1.) / 15);
    } else if (mode != "center" && mode != "half-center")
        throw std::runtime_error("Unknown alignment " + mode);
    double c = std::cos(radians), s = std::sin(radians);
    auto pixel = [&](int x, int y) {
        return x >= 0 && x < side && y >= 0 && y < side ? image[y * side + x] : 1.f;
    };
    std::vector<float> out(image.size());
    for (int y = 0; y < side; ++y)
        for (int x = 0; x < side; ++x) {
            double dx = x + .5 - cx - tx, dy = y + .5 - cy - ty;
            double col = c * dx + s * dy + cx - .5, row = -s * dx + c * dy + cy - .5;
            int i = std::floor(col), j = std::floor(row);
            double u = col - i, v = row - j;
            out[y * side + x] = float((1 - v) * ((1 - u) * pixel(i, j) + u * pixel(i + 1, j)) +
                                      v * ((1 - u) * pixel(i, j + 1) + u * pixel(i + 1, j + 1)));
        }
    return out;
}

} // namespace fingerprint
