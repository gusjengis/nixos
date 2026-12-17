set -eu
driver=$(dirname "$(readlink -f /run/opengl-driver/lib/libcuda.so.1)")
exec docker run --rm --name omega-qwen4 --network host \
  --device=/dev/nvidia0 --device=/dev/nvidiactl --device=/dev/nvidia-uvm \
  -v "$driver:/driver:ro" -v /var/lib/qwen4:/models:ro \
  -e LD_LIBRARY_PATH=/driver:/app:/usr/local/cuda/lib64 \
  ghcr.io/ggml-org/llama.cpp@sha256:975f38f9d9eebbd53c0c0eeb76f9c1589683ac2bc659173836c79fcd0c5b0f10 \
  --host 127.0.0.1 --port 18080 --alias qwen4:35b-a3b \
  -m /models/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf \
  --mmproj /models/mmproj-BF16.gguf --no-mmproj-offload \
  -c 65536 -np 1 -fa on -ctk q8_0 -ctv q8_0 --jinja --reasoning auto
