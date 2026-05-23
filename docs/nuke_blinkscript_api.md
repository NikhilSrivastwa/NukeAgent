# Nuke BlinkScript API Reference Manual

This manual provides an offline reference for writing C++ image-processing kernels inside Nuke's **BlinkScript** node.

---

## 1. BlinkScript Kernel Anatomy

Every BlinkScript kernel consists of a C++ class that defines inputs, outputs, parameters, and entry-point functions.

```cpp
kernel MyInvertKernel : ImageComputationKernel<ePixelWise>
{
  Image<eRead, eAccessPoint, eEdgeClamped> src; // Input image
  Image<eWrite> dst;                             // Output image

  param:
    float multiplier;                            // Slider parameter in Nuke GUI

  local:
    // Variables initialized once per thread execution
    float limit;

  // Declare parameters and binds
  void define() {
    defineParam(multiplier, "multiplier", 1.0f);
  }

  // Initializer (executed once before processing starts)
  void init() {
    limit = 1.0f;
  }

  // Processing loop (executed for every pixel position)
  void process(int2 pos) {
    // 1. Read input pixel value
    SampleType(src) inputPixel = src();
    
    // 2. Perform math
    SampleType(dst) outputPixel;
    outputPixel.x = (limit - inputPixel.x) * multiplier; // Red
    outputPixel.y = (limit - inputPixel.y) * multiplier; // Green
    outputPixel.z = (limit - inputPixel.z) * multiplier; // Blue
    outputPixel.w = inputPixel.w;                        // Alpha (pass through)
    
    // 3. Write output pixel value
    dst() = outputPixel;
  }
};
```

---

## 2. Execution & Access Specifications

### Execution Domains
- **`ePixelWise`**: The process function is executed once for each pixel. Highly optimized for color operations.
- **`eComponentWise`**: The process function runs separately for each channel (Red, Green, Blue, Alpha).

### Access Specifications
- **`eAccessPoint`**: Limits pixel reads to the exact coordinates (`pos`) currently being written to.
- **`eAccessRanged`**: Allows reading neighboring pixels (e.g. for box blur, edge detection, dilate/erode).

```cpp
// Ranged access declaration (allows offsets)
Image<eRead, eAccessRanged, eEdgeClamped> src;

void init() {
  // Define range of 1 pixel in all directions: [-1, 1] on x and y axes
  src.setRange(-1, -1, 1, 1);
}
```

---

## 3. Pixel Types and Helpers

### Types
- **`SampleType(image)`**: Automatically resolves to the vector type representing the channels (e.g. `float4` for RGBA).
- **`float4` / `float3` / `float2`**: Vector structures representing components `.x, .y, .z, .w` or `.r, .g, .b, .a`.

### Vector Operations
```cpp
float4 a(1.0f, 0.5f, 0.0f, 1.0f);
float4 b(0.5f, 0.5f, 0.5f, 1.0f);

// Arithmetic
float4 c = a * b;

// Dot product
float d = dot(a, b);

// Clamping
float4 clamped = clamp(a, 0.0f, 1.0f);
```

---

## 4. Ranged Access & Convolution

To sample offsets relative to the current position in `eAccessRanged`:

```cpp
// Sample offset (dx=1, dy=0) - pixel to the right
SampleType(src) rightPixel = src(1, 0);

// Sample offset (dx=-1, dy=-1) - bottom-left pixel
SampleType(src) bottomLeftPixel = src(-1, -1);
```
*(Useful for Sobel filters, edge enhancements, and custom blurs).*
