"""Exercise the actual ARM pass callback against a minimal render-pass fixture.

Usage: HYPRLAND_SOURCE=/path/to/pinned/source python3 -m unittest discover \
    -s home/features/desktop/hyprland -p test_portable_pass.py
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class PortablePassTest(unittest.TestCase):
    def test_callback_order_ownership_and_unload(self):
        source = os.environ.get("HYPRLAND_SOURCE")
        if not source:
            self.skipTest("HYPRLAND_SOURCE must name the pinned Hyprland source")
        patches = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(prefix="pass-callback-") as temporary:
            root = Path(temporary)
            for name in ("plugins/PluginSystem.cpp", "render/Renderer.cpp", "render/Renderer.hpp",
                         "render/pass/Pass.cpp", "render/pass/Pass.hpp"):
                target = root / "src" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(Path(source) / "src" / name, target)
            # Only the plugin and pass files are relevant to this fixture.
            for patch in ("portable-layer-render.patch", "portable-pass-render.patch"):
                result = subprocess.run(
                    ["patch", "--batch", "--fuzz=0", "-p1", "-i", str(patches / patch)],
                    cwd=root, capture_output=True, text=True,
                )
                if result.returncode:
                    self.fail(result.stdout + result.stderr)
            implementation = (root / "src/render/pass/Pass.cpp").read_text()
            implementation = implementation.split("namespace {", 1)[1]
            implementation = "namespace {" + implementation.split("void CRenderPass::simplify", 1)[0]
            header = (root / "src/render/pass/PassAddCallback.hpp").read_text()
            header = header.replace('#include "Pass.hpp"', "").replace("#pragma once", "")
            fixture = r'''
#include <cassert>
#include <memory>
#include <utility>
#include <vector>
template<class T> using UP = std::unique_ptr<T>;
namespace Render {
struct IPassElement { int id; };
class CRenderPass {
 public:
  struct SPassElementData { UP<IPassElement> element; };
  std::vector<SPassElementData> m_passElements;
  void add(UP<IPassElement>&&);
  void addOriginal(UP<IPassElement>&&);
};
}
using namespace Render;
'''
            fixture += header + implementation + r'''
int calls = 0;
UP<IPassElement> element(int id) { return std::make_unique<IPassElement>(id); }
void callback(PassAddOriginalV1 original, CRenderPass* pass, UP<IPassElement>&& el) {
 ++calls;
 original(pass, element(10));
 original(pass, std::move(el));
}
int main() {
 CRenderPass pass;
 int owner, other;
 pass.add(element(1));
 assert(calls == 0 && pass.m_passElements.size() == 1);
 assert(!hyprland_register_pass_add_v1(nullptr, callback));
 assert(!hyprland_register_pass_add_v1(&owner, nullptr));
 assert(hyprland_register_pass_add_v1(&owner, callback));
 assert(!hyprland_register_pass_add_v1(&other, callback));
 assert(!hyprland_unregister_pass_add_v1(&other, callback));
 assert(!hyprland_unregister_pass_add_v1(&owner, nullptr));
 pass.add(element(2));
 assert(calls == 1 && pass.m_passElements.size() == 3);
 assert(pass.m_passElements[1].element->id == 10);
 assert(pass.m_passElements[2].element->id == 2);
 clearPassAddCallbackForOwner(&other);
 pass.add(element(3));
 assert(calls == 2);
 assert(hyprland_unregister_pass_add_v1(&owner, callback));
 pass.add(element(4));
 assert(calls == 2);
 assert(hyprland_register_pass_add_v1(&owner, callback));
 clearPassAddCallbackForOwner(&owner);
 pass.add(element(5));
 assert(calls == 2 && pass.m_passElements.back().element->id == 5);
 assert(hyprland_register_pass_add_v1(&other, callback));
 assert(hyprland_unregister_pass_add_v1(&other, callback));
}
'''
            (root / "test.cpp").write_text(fixture)
            subprocess.run(["c++", "-std=c++23", "-Werror",
                            "test.cpp", "-o", "test"], cwd=root, check=True)
            subprocess.run([str(root / "test")], check=True)


if __name__ == "__main__":
    unittest.main()
