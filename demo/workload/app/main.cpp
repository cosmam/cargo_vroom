#include "quote.h"

#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <string_view>

extern "C" const char *vroom_platform();

int main(int argc, char **argv) {
    if (argc > 2 || (argc == 2 && std::string_view(argv[1]) != "--installed")) {
        std::cerr << "Usage: vroom-quote [--installed]\n";
        return 2;
    }
    std::string currency;
    if (argc == 2) {
        const auto bin = std::filesystem::canonical("/proc/self/exe").parent_path();
        std::ifstream resource(bin / "../share/vroom-demo/runtime.conf");
        if (!(resource >> currency)) {
            std::cerr << "Cannot read runtime.conf in the installation tree\n";
            return 1;
        }
    }
    std::cout << "quote=" << quote(7) << " platform=" << vroom_platform();
    if (!currency.empty()) {
        std::cout << " currency=" << currency;
    }
    std::cout << '\n';
}
