// Restore flx _Branch_MinutiaMap at upstream 7accfca, using the pinned checkpoint.
#include "onnx_model.h"
#include <fstream>
#include <iostream>
#include <numeric>
using namespace deepprint;
using Shape = std::vector<int64_t>;
Field str(unsigned number, const std::string &value) { return {number, 2, 0, value}; }
Field num(unsigned number, int64_t value) { return {number, 0, static_cast<uint64_t>(value), {}}; }
Field output(const std::string &name, const Shape &dims) {
    Message shape;
    for (auto d : dims)
        shape.push_back(str(1, encode({num(1, d)})));
    return str(12,
               encode({str(1, name), str(2, encode({str(1, encode({num(1, 1), str(2, encode(shape))}))}))}));
}
void initializer(Message &graph, std::ifstream &checkpoint, const std::string &name, const Shape &shape,
                 int64_t offset) {
    int64_t count = 1;
    Message t;
    for (auto dim : shape) {
        count *= dim;
        t.push_back(num(1, dim));
    }
    std::string bytes(count * sizeof(float), '\0');
    checkpoint.seekg(offset);
    if (!checkpoint.read(bytes.data(), bytes.size()))
        throw std::runtime_error("Checkpoint read failed");
    t.push_back(num(2, 1));
    t.push_back(str(8, name));
    t.push_back(str(9, bytes));
    graph.push_back(str(5, encode(t)));
}
int main(int argc, char **argv) {
    try {
        if (argc != 4)
            throw std::runtime_error("map_model MODEL CHECKPOINT NEW_MODEL");
        if (sha256(argv[2]) != checkpointHash)
            throw std::runtime_error("Unexpected checkpoint");
        auto proto = decode(readFile(argv[1]));
        auto graph = decode(field(proto, 7).bytes);
        std::string input;
        for (const auto &f : graph)
            if (f.number == 1) {
                auto n = decode(f.bytes);
                for (auto &x : n)
                    if (x.number == 3 && x.bytes == "/minutia_embedding/_0_block/_0_block.0/Conv")
                        input = field(n, 1).bytes;
            }
        if (input.empty())
            throw std::runtime_error("Cannot locate minutia stem");
        std::ifstream cp(argv[2], std::ios::binary);
        const std::vector<Shape> shapes{{384, 128, 3, 3}, {128, 128, 7, 7}, {128, 32, 3, 3}, {6, 32, 3, 3}};
        const int64_t offsets[][2] = {
            {5445504, 7215104}, {7215744, 10427136}, {10427776, 10575360}, {10575616, 10582656}};
        for (unsigned i = 0; i < 4; ++i) {
            bool transpose = i % 2 == 0;
            auto name = "study_map_" + std::to_string(i);
            auto &shape = shapes[i];
            initializer(graph, cp, name + "_w", shape, offsets[i][0]);
            initializer(graph, cp, name + "_b", {shape[transpose ? 1 : 0]}, offsets[i][1]);
            int stride = transpose ? 2 : 1;
            graph.push_back(str(
                1, encode({str(1, input), str(1, name + "_w"), str(1, name + "_b"), str(2, name),
                           str(3, name), str(4, transpose ? "ConvTranspose" : "Conv"),
                           str(5, encode({str(1, "strides"), num(8, stride), num(8, stride), num(20, 7)})),
                           str(5, encode({str(1, "kernel_shape"), num(8, shape[2]), num(8, shape[3]),
                                          num(20, 7)}))})));
            input = name;
        }
        graph.push_back(output(input, {1, 6, 129, 129}));
        graph.push_back(output("/binarize/Pad_1_output_0", {1, 1, 299, 299}));
        graph.push_back(output("/binarize/Cast_3_output_0", {1, 1, 299, 299}));
        field(proto, 7).bytes = encode(graph);
        graph.clear();
        writeNew(argv[3], encode(proto));
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
