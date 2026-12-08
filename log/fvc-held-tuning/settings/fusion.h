#pragma once
struct FusionRule { double center, shift, cutoff; };
inline constexpr FusionRule fvcFusion[3]={
{0.5,0.0,-0.3792830640825575},
{0.35,0.15,-0.3088568081762745},
{0.1,0.15,-0.28280609559405046}};
