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
    attribute def LOXAmmount;

    attribute def dimensions {
        attribute length : lengthValue;
        attribute width : lengthValue;
        attribute height : lengthValue;
        attribute volume = length * width * height;
        attribute upAxis : axisOrientation;
        attribute X : lengthValue;
        attribute Y : lengthValue;
        attribute Z : lengthValue;
    }

    part def LSP1 {
        attribute LSP1Dimensions : dimensions;
        attribute missionDuration : timeValue;
    }

    part def HabitationModule {
        attribute HabitationModuleDimensions : dimensions; 
        attribute geometry : geometryType;
        attribute material : materialType;

        attribute constantPowerRate : powerRateValue;
        attribute totalEnergyConsumed : energyValue;
    }

    part def ISRUPlant {
        attribute ISRUPlantDimensions : dimensions;
        attribute geometry : geometryType;
        attribute material : materialType;

        attribute waterMolarMass : molarMassValue;
        attribute ilmeniteMolarMass : molarMassValue;
        attribute oxygenMolarMass : molarMassValue;

        attribute excavationEnergyCoeff : Real;
        attribute transportEnergyCoeff : Real;
        attribute reactorEnergyCoeff : Real;
        attribute electrolysisEnergyCoeff : Real;
        attribute liquefactionEnergyCoeff : Real;

        attribute processingRate : processingRateValue;
        attribute conversionEfficiency : conversionEfficiencyValue;
        attribute regHeadGrade : regHeadGradeValue;
        attribute ilmeniteRecoveryFraction : ilmeniteRecoveryFractionValue;
        attribute beneficiationRegolithMultiplier : multiplierValue;
        attribute waterRecoveryFraction : Real;
        attribute joulesPerKWh = 3600000;
        attribute lunarGravity : gravityValue;
        attribute LOXStored : LOXAmmount;
        attribute totalEnergyConsumed : energyValue;
        attribute liftHeight : lengthValue;
        attribute gangueTransportDistance : lengthValue;
    }

    part def LaunchLandingZone {
        attribute LauchLandingZoneDimensions : dimensions; 
        attribute geometry : geometryType;
        attribute material : materialType;

        attribute loxCapacity : LOXAmmount;
        attribute loxStored : LOXAmmount;
        attribute utilitiesPowerRate : powerRateValue;
        attribute totalEnergyConsumed : energyValue;
        attribute chillingPowerPerKgLox = 0.31;
    }

    part def PropellantDepot {
        attribute PropellantDepotDimensions : dimensions; 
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
        attribute LOXRoverDimensions : dimensions; 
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
        attribute SolarPowerSystemDimensions : dimensions; 
        attribute geometry : geometryType;
        attribute material : materialType;

        attribute powerOutput = 100;
        attribute powerDegradationFactor : Real;
        attribute batteryCapacity = 500;
        attribute batteryDegradationFactor : Real;
        attribute batteryCharge = 500;
        attribute totalEnergyGenerated : energyValue;
        attribute totalEnergyFromBattery : energyValue;
    }

    part def RegolithRover {
        attribute RegolithRoverDimensions : dimensions; 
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

    part def ISRUExcavation {
        attribute ISRUExcavationDimensions : dimensions;
        attribute geometry : geometryType;
        attribute material : materialType;

        attribute angleUnit = "deg";
        attribute pressureUnit = "kPa";
        attribute massUnit = "kg";
        attribute lengthUnit = "m";
        attribute rX_deg = 0;
        attribute rY_deg = 0;
        attribute rZ_deg = 0;

        attribute excavationEnergyCoeff : Real;
    }

}
