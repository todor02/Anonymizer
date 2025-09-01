#!/bin/bash
set -e

# Desired minimum versions
MIN_PYTHON="3.11"
MIN_PIP="25.2"
MIN_SETUPTOOLS="80.9.0"
MIN_WHEEL="0.45.1"

# --- 1. Check Python version ---
if ! command -v python3 &> /dev/null; then
    echo "Python not found. Please install Python ${MIN_PYTHON}+ manually."
    exit 1
fi

PY_VER=$(python3 --version | awk '{print $2}')
echo "Python version ${PY_VER} detected."

if [ "$(printf '%s\n' "$MIN_PYTHON" "$PY_VER" | sort -V | head -n1)" != "$MIN_PYTHON" ]; then
    echo "Python version meets requirement."
else
    echo "Python version is different than ${MIN_PYTHON}. Please update manually if bugs occurs."
fi

# --- 2. Check pip version ---
PIP_VER=$(python3 -m pip --version 2>/dev/null | awk '{print $2}' || echo "0")
if [ "$(printf '%s\n' "$MIN_PIP" "$PIP_VER" | sort -V | head -n1)" != "$MIN_PIP" ]; then
    echo "Upgrading pip to ${MIN_PIP} or higher..."
    python3 -m pip install --upgrade pip --disable-pip-version-check --index-url https://pypi.org/simple --timeout 10
else
    echo "Pip version ${PIP_VER} meets requirement."
fi

# --- 3. Check setuptools version ---
SETUPTOOLS_VER=$(python3 -m pip show setuptools 2>/dev/null | grep Version | awk '{print $2}' || echo "0")
if [ "$(printf '%s\n' "$MIN_SETUPTOOLS" "$SETUPTOOLS_VER" | sort -V | head -n1)" != "$MIN_SETUPTOOLS" ]; then
    echo "Upgrading setuptools to ${MIN_SETUPTOOLS} or higher..."
    python3 -m pip install --upgrade setuptools --disable-pip-version-check --index-url https://pypi.org/simple --timeout 10
else
    echo "Setuptools version ${SETUPTOOLS_VER} meets requirement."
fi

# --- 4. Check wheel version ---
WHEEL_VER=$(python3 -m pip show wheel 2>/dev/null | grep Version | awk '{print $2}' || echo "0")
if [ "$(printf '%s\n' "$MIN_WHEEL" "$WHEEL_VER" | sort -V | head -n1)" != "$MIN_WHEEL" ]; then
    echo "Upgrading wheel to ${MIN_WHEEL} or higher..."
    python3 -m pip install --upgrade wheel --disable-pip-version-check --index-url https://pypi.org/simple --timeout 10
else
    echo "Wheel version ${WHEEL_VER} meets requirement."
fi

# --- 5. Continue with project installation ---
SCRIPT_DIR=$(dirname "$(readlink -f "$0")")
cd "$SCRIPT_DIR"

if [ ! -f pyproject.toml ]; then
    echo "ERROR: pyproject.toml not found in $SCRIPT_DIR"
    exit 1
fi

python3 -m pip install -e . --disable-pip-version-check --index-url https://pypi.org/simple --timeout 10

echo -e "\e[32mAnonymizer installed successfully!\e[0m"