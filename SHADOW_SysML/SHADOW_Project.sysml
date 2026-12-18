package SHADOW_Project {
    private import SysML::*;
    private import SI::*;
    private import ISQBase::*;
    private import ScalarValues::*;
    
    attribute def timeValue;
    attribute def lengthValue;
    attribute def angularValue;
    attribute def metersPerUnitValue;
    attribute def axisOrientation;
    attribute def powerRateValue;
    attribute def energyValue;
    attribute def massValue;
    attribute def molarMassValue;
    attribute def geometryType;
    attribute def materialType;
    attribute def gravityValue;
    attribute def processingRateValue;
    attribute def conversionEfficiencyValue;
    attribute def regHeadGradeValue;
    attribute def ilmeniteRecoveryFractionValue;
    attribute def multiplierValue;
    attribute def waterRecoveryFractionValue;
    attribute def LOXammount;

    part def LSP1 {
        attribute length : lengthValue;
        attribute width : lengthValue;
        attribute height : lengthValue;
        attribute metersPerUnit : metersPerUnitValue;
        attribute upAxis : axisOrientation;
        attribute X : X;
        attribute Y : Y;
        attribute Z : Z;
        attribute missionDuration : timeValue;
    }

    part def HabitationModule {
        attribute length : lengthValue;
        attribute width : lengthValue;
        attribute height : lengthValue;
        attribute metersPerUnit : metersPerUnitValue;
        attribute upAxis : axisOrientation;
        attribute X : X;
        attribute Y : Y;
        attribute Z : Z;
        attribute HabitationModule_volume = length * width * height * metersPerUnit ^ 3 * 1000;
        attribute geometry : geometryType;
        attribute material : materialType;
        attribute constantPowerRate : powerRateValue;
        attribute totalEnergyConsumed : energyValue;
    }

    part def ISRUPlant {
        attribute length : lengthValue;
        attribute width : lengthValue;
        attribute height : lengthValue;
        attribute metersPerUnit : metersPerUnitValue;
        attribute upAxis : axisOrientation;
        attribute X : X;
        attribute Y : Y;
        attribute Z : Z;
        attribute processingRate : processingRateValue;
        attribute conversionEfficiency : conversionEfficiencyValue;
        attribute regHeadGrade : regHeadGradeValue;
        attribute ilmeniteRecoveryFraction : ilmeniteRecoveryFractionValue;
        attribute beneficiationRegolithMultiplier : multiplierValue;
        attribute waterRecoveryFraction : waterRecoveryFractionValue;
        attribute waterMolarMass : molarMassValue;
        attribute ilmeniteMolarMass : molarMassValue;
        attribute oxygenMolarMass : molarMassValue;
        attribute joulesPerKWh = 3600000;
        attribute lunarGravity : gravityValue;
        attribute LOXStored : LOXammount;
        attribute totalEnergyConsumed = 0;
        attribute excavationEnergyCoeff : Real;
    }

    part def LaunchLandingZone {
        attribute length : lengthValue;
        attribute width : lengthValue;
        attribute height : lengthValue;
        attribute metersPerUnit : metersPerUnitValue;
        attribute upAxis : axisOrientation;
        attribute X : X;
        attribute Y : Y;
        attribute Z : Z;
        attribute LaunchLandingZone_volume = length * width * height * metersPerUnit ^ 3 * 1000;
        attribute geometry : geometryType;
        attribute material : materialType;
        attribute loxCapacity : LOXammount;
        attribute loxStored : LOXammount;
        attribute utilitiesPowerRate : powerRateValue;
        attribute totalEnergyConsumed : energyValue;
        attribute chillingPowerPerKgLox = 0.31;
    }

    part def PropellantDepot {
        attribute length : lengthValue;
        attribute width : lengthValue;
        attribute height : lengthValue;
        attribute metersPerUnit : metersPerUnitValue;
        attribute upAxis : axisOrientation;
        attribute X = 0;
        attribute Y = 5;
        attribute Z = 0;
        attribute PropellantDepot_volume = length * width * height * metersPerUnit ^ 3 * 1000;
        attribute geometry : geometryType;
        attribute material : materialType;
        attribute angleUnit = "deg";
        attribute pressureUnit = "kPa";
        attribute massUnit = "kg";
        attribute lengthUnit = "m";
        attribute rX_deg = 0;
        attribute rY_deg = 0;
        attribute rZ_deg = 0;
    }

    part def LOXRover {
        attribute length : lengthValue;
        attribute width : lengthValue;
        attribute height : lengthValue;
        attribute metersPerUnit : metersPerUnitValue;
        attribute upAxis : axisOrientation;
        attribute X = 0;
        attribute Y = 0;
        attribute Z = 0;
        attribute LOXRover_volume = length * width * height * metersPerUnit ^ 3 * 1000;
        attribute geometry : geometryType;
        attribute material : materialType;
        attribute batteryCapacity = 100;
        attribute maxCapacity = 5000;
        attribute energyPerKmPerKg = 3.4E-4;
        attribute batteryCharge = 100;
        attribute totalDistanceTraveled : lengthValue;
        attribute totalEnergyConsumed : energyValue;
        attribute hoursPerKm = 5;
    }

    part def SolarPowerSystem {
        attribute length : lengthValue;
        attribute width : lengthValue;
        attribute height : lengthValue;
        attribute metersPerUnit : metersPerUnitValue;
        attribute upAxis : axisOrientation;
        attribute X = 0;
        attribute Y = 0;
        attribute Z = 0;
        attribute SolarPowerSystem_volume = length * width * height * metersPerUnit ^ 3 * 1000;
        attribute geometry : geometryType;
        attribute material : materialType;
    }

    part def RegolithRover {
        attribute length : lengthValue;
        attribute width : lengthValue;
        attribute height : lengthValue;
        attribute metersPerUnit : metersPerUnitValue;
        attribute upAxis : axisOrientation;
        attribute X = 0;
        attribute Y = 0;
        attribute Z = 0;
        attribute RegolithRover_volume = length * width * height * metersPerUnit ^ 3 * 1000;
        attribute geometry : geometryType;
        attribute material : materialType;
        attribute batteryCapacity = 100;
        attribute maxCapacity = 5000;
        attribute energyPerKmPerKg = 3.4E-4;
        attribute batteryCharge = 100;
        attribute totalDistanceTraveled : lengthValue;
        attribute totalEnergyConsumed : energyValue;
        attribute hoursPerKm = 5;
    }

}
